"""Thin, synchronous ffmpeg/ffprobe helpers (run them via asyncio.to_thread). Every call has a timeout;
failures raise EngineError with the tail of ffmpeg's stderr."""

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from prodoc.core.filetypes import extension
from prodoc.engines.base import EngineError

FFMPEG = shutil.which("ffmpeg") or "/usr/bin/ffmpeg"
FFPROBE = shutil.which("ffprobe") or "/usr/bin/ffprobe"
PREVIEW_INTERVAL_S = 10.0  # video preview: ?page=N → frame at (N-1) * 10 s


def available() -> bool:
    return Path(FFMPEG).exists() and Path(FFPROBE).exists()


def run(args: list[str], timeout: float) -> subprocess.CompletedProcess:
    if not available():
        raise EngineError("ffmpeg/ffprobe are not installed on this deployment.")
    try:
        p = subprocess.run(args, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise EngineError(f"{Path(args[0]).name} timed out after {int(timeout)} s.") from None
    if p.returncode != 0:
        tail = p.stderr.decode(errors="replace").strip().splitlines()[-3:]
        raise EngineError(f"{Path(args[0]).name} failed: {' / '.join(tail) or p.returncode}")
    return p


def write_input(tmp: Path, data: bytes, filename: str) -> Path:
    path = tmp / f"input.{extension(filename) or 'bin'}"
    path.write_bytes(data)
    return path


def _fraction(v: str | None) -> float | None:
    if not v or v in ("0/0", "N/A"):
        return None
    try:
        if "/" in v:
            n, d = v.split("/")
            return round(float(n) / float(d), 3) if float(d) else None
        return round(float(v), 3)
    except ValueError:
        return None


def probe(path: Path) -> dict[str, Any]:
    p = run([FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)], 60)
    raw = json.loads(p.stdout or b"{}")
    fmt = raw.get("format") or {}
    streams = []
    for s in raw.get("streams") or []:
        st: dict[str, Any] = {"index": s.get("index"), "codec_type": s.get("codec_type"), "codec_name": s.get("codec_name")}
        if s.get("codec_type") == "video":
            st.update(width=s.get("width"), height=s.get("height"),
                      fps=_fraction(s.get("avg_frame_rate")) or _fraction(s.get("r_frame_rate")))
        elif s.get("codec_type") == "audio":
            st.update(sample_rate=int(s["sample_rate"]) if s.get("sample_rate") else None,
                      channels=s.get("channels"), channel_layout=s.get("channel_layout"))
        if s.get("duration"):
            st["duration_s"] = _fraction(s["duration"])
        if (s.get("tags") or {}).get("language"):
            st["language"] = s["tags"]["language"]
        streams.append(st)
    duration = _fraction(fmt.get("duration")) or max((s.get("duration_s") or 0 for s in streams), default=0)
    return {
        "duration_s": duration or 0.0,
        "format": fmt.get("format_name"),
        "bit_rate": int(fmt["bit_rate"]) if str(fmt.get("bit_rate", "")).isdigit() else None,
        "has_audio": any(s["codec_type"] == "audio" for s in streams),
        "has_video": any(s["codec_type"] == "video" and s.get("codec_name") not in ("mjpeg", "png") for s in streams),
        "streams": streams,
    }


def extract_audio(src: Path, dst: Path, duration: float) -> Path:
    """Normalize to 16 kHz mono 16-bit PCM WAV (what speech models expect)."""
    run([FFMPEG, "-nostdin", "-hide_banner", "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
         "-c:a", "pcm_s16le", str(dst)], timeout=300 + duration)
    return dst


def split_audio(wav: Path, out_dir: Path, duration: float, chunk_s: float) -> list[tuple[Path, float]]:
    """Cut into ≤chunk_s pieces; returns (path, offset_seconds) pairs."""
    if duration <= chunk_s:
        return [(wav, 0.0)]
    chunks, start, k = [], 0.0, 0
    while start < duration - 0.05:
        out = out_dir / f"chunk-{k:04d}.wav"
        run([FFMPEG, "-nostdin", "-hide_banner", "-y", "-ss", f"{start:.3f}", "-t", f"{chunk_s:.3f}",
             "-i", str(wav), "-c:a", "pcm_s16le", str(out)], timeout=120 + chunk_s)
        chunks.append((out, start))
        start += chunk_s
        k += 1
    return chunks


_SHOWINFO = re.compile(r"\[Parsed_showinfo[^\]]*\]\s+n:\s*(\d+).*?pts_time:\s*([0-9.]+)")


def extract_frames(src: Path, out_dir: Path, duration: float, mode: str, *, scene_threshold: float = 0.3,
                   interval_s: float = 10.0, max_frames: int = 100, max_width: int = 1280) -> list[dict[str, Any]]:
    """Scene-change keyframes (always including the first frame) or fixed-interval frames, as PNGs.
    Returns [{path, timestamp_s}] in order."""
    scale = f"scale='min({int(max_width)},iw)':-2"
    if mode == "interval":
        vf = f"fps=1/{float(interval_s)},{scale},showinfo"
    else:
        vf = f"select='eq(n,0)+gt(scene,{float(scene_threshold)})',{scale},showinfo"
    pattern = out_dir / "frame-%04d.png"
    p = run([FFMPEG, "-nostdin", "-hide_banner", "-y", "-i", str(src), "-an", "-vf", vf, "-vsync", "vfr",
             "-frames:v", str(int(max_frames)), str(pattern)], timeout=300 + 2 * duration)
    times = [float(m.group(2)) for m in _SHOWINFO.finditer(p.stderr.decode(errors="replace"))]
    files = sorted(out_dir.glob("frame-*.png"))
    out = []
    for i, f in enumerate(files):
        t = times[i] if i < len(times) else (i * interval_s if mode == "interval" else None)
        out.append({"path": f, "timestamp_s": round(t, 3) if t is not None else None})
    return out


def poster_frame(data: bytes, filename: str, index: int = 1, max_width: int = 1280) -> bytes | None:
    """PNG of the Nth sampled preview frame ((N-1) * PREVIEW_INTERVAL_S); None if past the end."""
    with tempfile.TemporaryDirectory(prefix="prodoc-poster-") as d:
        tmp = Path(d)
        src = write_input(tmp, data, filename)
        out = tmp / "poster.png"
        t = max(0, index - 1) * PREVIEW_INTERVAL_S
        run([FFMPEG, "-nostdin", "-hide_banner", "-y", "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1",
             "-vf", f"scale='min({int(max_width)},iw)':-2", str(out)], timeout=60)
        return out.read_bytes() if out.exists() and out.stat().st_size else None
