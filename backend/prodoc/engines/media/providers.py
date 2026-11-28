"""Speech-to-text providers.

  "faster_whisper"  local CTranslate2 Whisper (lazy import; unavailable unless `faster-whisper` is installed).
                    Model size = config.model (default "small").
  "int_..."         an `openai_compatible` integration → POST {base_url}/audio/transcriptions (multipart,
                    response_format=verbose_json). Works with OpenAI, Groq, speaches / faster-whisper-server and
                    other local Whisper servers. Model = config.model or the integration's model.
Long audio is cut into ≤10-minute chunks by the engine; providers transcribe one chunk and return segments
relative to that chunk.
"""

import asyncio
import math
from importlib.util import find_spec
from pathlib import Path
from typing import Any

import httpx

from prodoc.engines.base import EngineError
from prodoc.engines.media.transcript import Segment, Transcript

LOCAL_PROVIDERS = {"faster_whisper"}


def faster_whisper_installed() -> bool:
    try:
        return find_spec("faster_whisper") is not None
    except (ValueError, ImportError):
        return False


_WHISPER_CACHE: dict[tuple, Any] = {}


def _faster_whisper_sync(wav: Path, model_size: str, language: str | None, settings: dict[str, Any]) -> Transcript:
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:
        raise EngineError("faster-whisper is not installed (pip install faster-whisper).") from e
    key = (model_size, settings.get("device", "auto"), settings.get("compute_type", "default"))
    model = _WHISPER_CACHE.get(key)
    if model is None:
        model = _WHISPER_CACHE[key] = WhisperModel(model_size, device=key[1], compute_type=key[2])
    segments, info = model.transcribe(str(wav), language=language or None,
                                      vad_filter=bool(settings.get("vad_filter", True)))
    out = []
    for s in segments:  # generator: decoding happens here
        text = (s.text or "").strip()
        if not text:
            continue
        lp = getattr(s, "avg_logprob", None)
        out.append(Segment(float(s.start), float(s.end), text,
                           confidence=math.exp(lp) if isinstance(lp, (int, float)) else None))
    return Transcript(out, getattr(info, "language", None), float(getattr(info, "duration", 0) or 0),
                      f"faster-whisper/{model_size}")


async def transcribe_faster_whisper(wav: Path, model_size: str, language: str | None,
                                    settings: dict[str, Any]) -> Transcript:
    return await asyncio.to_thread(_faster_whisper_sync, wav, model_size, language, settings)


def _raise_for(r: httpx.Response, name: str) -> None:
    if r.status_code in (401, 403):
        raise EngineError(f"{name}: authentication failed ({r.status_code}) — check the API key.")
    if r.status_code in (400, 404, 413, 415, 422):
        raise EngineError(f"{name}: request rejected ({r.status_code}): {r.text[:300]}")
    r.raise_for_status()  # 429 / 5xx → retried by the job runner


async def transcribe_openai_compatible(wav: Path, settings: dict[str, Any], model: str, language: str | None,
                                       diarize: bool, name: str) -> Transcript:
    base = (settings.get("base_url") or "").rstrip("/")
    if not base:
        raise EngineError(f"Integration '{name}' has no base_url.")
    data: dict[str, Any] = {"model": model, "response_format": "verbose_json",
                            "timestamp_granularities[]": "segment"}
    if language:
        data["language"] = language
    headers = {"Authorization": f"Bearer {settings['api_key']}"} if settings.get("api_key") else {}
    files = {"file": (wav.name, wav.read_bytes(), "audio/wav")}
    async with httpx.AsyncClient(timeout=httpx.Timeout(900.0, connect=10.0)) as c:
        r = await c.post(f"{base}/audio/transcriptions", data=data, files=files, headers=headers)
    _raise_for(r, name)
    try:
        body = r.json()
    except ValueError:
        body = {"text": r.text}
    segs = []
    for s in body.get("segments") or []:
        text = str(s.get("text", "")).strip()
        if not text:
            continue
        lp = s.get("avg_logprob")
        speaker = s.get("speaker") if diarize else None
        segs.append(Segment(float(s.get("start", 0)), float(s.get("end", 0)), text,
                            speaker=str(speaker) if speaker is not None else None,
                            confidence=math.exp(lp) if isinstance(lp, (int, float)) else None))
    duration = float(body.get("duration") or 0)
    if not segs and str(body.get("text", "")).strip():  # plain json response: one segment for the chunk
        segs = [Segment(0.0, duration, str(body["text"]).strip())]
    return Transcript(segs, body.get("language"), duration, body.get("model") or model)
