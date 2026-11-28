"""Media engine ("media"): audio & video intelligence (plan §2, Module 7).

Every run probes the file with ffprobe (duration, container, streams → document.metadata["media"]).
  task "transcribe" (default): audio → 16 kHz mono WAV → ≤10-min chunks → speech-to-text provider →
      media/transcript.{json,srt,vtt,txt} + a time-based Document Model (see media/transcript.py).
  task "frames" (video): scene-change keyframes (`select='gt(scene,T)'`, plus the first frame) or fixed-interval
      frames → media/frames/frame-NNNN.png + media/frames.json with timestamps.
"""

import asyncio
import tempfile
from pathlib import Path
from typing import Any

from prodoc.engines.base import EngineError, EngineInfo, EngineResult, JobContext, ProcessingEngine
from prodoc.engines.media import ffmpeg
from prodoc.engines.media import providers as stt
from prodoc.engines.media.transcript import (
    Transcript, to_document_model, to_json, to_srt, to_txt, to_vtt,
)
from prodoc.integrations.credentials import IntegrationError, resolve_integration

TASKS = ("transcribe", "frames")
MAX_CHUNK_S = 600.0
STT_INTEGRATION_TYPES = {"openai_compatible"}


class MediaEngine(ProcessingEngine):
    info = EngineInfo(
        engine_id="media",
        name="Audio & Video",
        version="0.1.0",
        description="Speech transcription with timestamps (SRT/VTT/text + a searchable transcript model), media "
                    "probing, and scene/keyframe extraction from video.",
        input_types=["audio", "video"],
        output_types=["transcript", "subtitles_srt", "subtitles_vtt", "transcript_text", "document_model",
                      "video_frame", "frames_manifest"],
        capabilities=["speech_transcription", "language_detection", "subtitle_generation", "scene_detection",
                      "frame_extraction", "media_probe", "speaker_diarization"],
        default_provider="auto",
        config_schema={
            "type": "object",
            "properties": {
                "task": {"enum": list(TASKS), "default": "transcribe"},
                "language": {"type": "string", "description": "Spoken language hint (ISO 639-1, e.g. en, hi). Default: auto-detect."},
                "model": {"type": "string", "description": "faster-whisper size (tiny/base/small/medium/large-v3) or the "
                                                           "API model (whisper-1, whisper-large-v3, Systran/faster-whisper-small...). "
                                                           "Default: 'small' locally, else the integration's model."},
                "diarize": {"type": "boolean", "default": False,
                            "description": "Best effort: keeps speaker labels when the provider returns them."},
                "chunk_seconds": {"type": "number", "default": 600, "minimum": 10, "maximum": 600},
                "page_seconds": {"type": "number", "default": 60, "description": "Transcript model: seconds per page."},
                "frame_mode": {"enum": ["scene", "interval"], "default": "scene"},
                "scene_threshold": {"type": "number", "default": 0.3, "minimum": 0.01, "maximum": 1},
                "frame_interval_s": {"type": "number", "default": 10, "minimum": 0.1},
                "max_frames": {"type": "integer", "default": 100, "minimum": 1, "maximum": 1000},
                "max_width": {"type": "integer", "default": 1280, "minimum": 64, "maximum": 7680},
            },
        },
    )

    def get_capabilities(self) -> EngineInfo:
        info = self.info.model_copy()
        info.providers = [
            {"name": "auto", "description": "faster_whisper if installed (frames need no provider).", "available": True},
            {"name": "faster_whisper", "description": "Local Whisper (CTranslate2). pip install faster-whisper",
             "category": "local", "available": stt.faster_whisper_installed(), "requires_integration": False},
            {"name": "openai_compatible", "description": "POST /audio/transcriptions — OpenAI, Groq, speaches / "
             "faster-whisper-server. Pass the integration id as provider.", "category": "cloud",
             "available": False, "requires_integration": True},
        ]
        return info

    def resolve_provider(self, requested: str | None) -> str:
        spec = requested or "auto"
        if spec in ("auto", "builtin") or spec.startswith("int_"):
            return spec
        if spec == "faster_whisper":
            if not stt.faster_whisper_installed():
                raise EngineError("Provider 'faster_whisper' is not installed on this deployment (pip install faster-whisper).")
            return spec
        raise EngineError(f"Unknown provider '{spec}' for engine 'media'. Use auto, faster_whisper or an "
                          "openai_compatible integration id.")

    async def process(self, ctx: JobContext) -> EngineResult:
        cfg = ctx.config
        task = cfg.get("task") or "transcribe"
        if task not in TASKS:
            raise EngineError(f"Unknown task '{task}' (use one of: {', '.join(TASKS)}).")
        d = ctx.document
        if task == "frames" and d.kind != "video":
            raise EngineError("Frame extraction needs a video file.")
        data = await ctx.read_original()
        with tempfile.TemporaryDirectory(prefix="prodoc-media-") as tmpdir:
            tmp = Path(tmpdir)
            src = ffmpeg.write_input(tmp, data, d.filename)
            info = await asyncio.to_thread(ffmpeg.probe, src)
            d.metadata_ = {**(d.metadata_ or {}), "media": info, "duration_s": info["duration_s"]}
            if task == "frames":
                return await self._frames(ctx, src, tmp, info)
            return await self._transcribe(ctx, src, tmp, info)

    async def _frames(self, ctx: JobContext, src: Path, tmp: Path, info: dict[str, Any]) -> EngineResult:
        cfg = ctx.config
        if not info["has_video"]:
            raise EngineError("This file has no video stream.")
        mode = cfg.get("frame_mode") or "scene"
        if mode not in ("scene", "interval"):
            raise EngineError("frame_mode must be 'scene' or 'interval'.")
        out_dir = tmp / "frames"
        out_dir.mkdir()
        frames = await asyncio.to_thread(
            ffmpeg.extract_frames, src, out_dir, info["duration_s"], mode,
            scene_threshold=float(cfg.get("scene_threshold", 0.3)),
            interval_s=float(cfg.get("frame_interval_s", 10)),
            max_frames=int(cfg.get("max_frames", 100)), max_width=int(cfg.get("max_width", 1280)))
        from PIL import Image

        manifest, ids = [], []
        for i, f in enumerate(frames, 1):
            png = f["path"].read_bytes()
            with Image.open(f["path"]) as im:
                w, h = im.size
            path = f"media/frames/frame-{i:04d}.png"
            art = await ctx.save(path, png, "video_frame", content_type="image/png",
                                 metadata={"index": i, "timestamp_s": f["timestamp_s"], "width": w, "height": h})
            ids.append(art.id)
            manifest.append({"index": i, "timestamp_s": f["timestamp_s"], "path": path, "artifact_id": art.id,
                             "width": w, "height": h})
        params = ({"scene_threshold": float(cfg.get("scene_threshold", 0.3))} if mode == "scene"
                  else {"frame_interval_s": float(cfg.get("frame_interval_s", 10))})
        man = await ctx.save("media/frames.json", {"mode": mode, **params, "duration_s": info["duration_s"],
                                                   "frames": manifest}, "frames_manifest", depends_on=ids)
        return EngineResult(summary={"task": "frames", "mode": mode, **params, "frames": len(manifest),
                                     "duration_s": info["duration_s"], "timestamps": [m["timestamp_s"] for m in manifest]},
                            artifact_ids=[man.id, *ids])

    async def _transcribe(self, ctx: JobContext, src: Path, tmp: Path, info: dict[str, Any]) -> EngineResult:
        cfg = ctx.config
        d = ctx.document
        if not info["has_audio"]:
            raise EngineError("This file has no audio stream to transcribe.")
        spec = ctx.provider or "auto"
        language = cfg.get("language") or None
        diarize = bool(cfg.get("diarize"))
        warnings: list[str] = []
        if spec in ("auto", "faster_whisper") and stt.faster_whisper_installed():
            spec = "faster_whisper"
        elif spec in ("auto", "builtin", "faster_whisper"):
            raise EngineError("No speech-to-text provider available: install faster-whisper, or pass an "
                              "openai_compatible integration id (OpenAI, Groq, a local Whisper server) as provider.")

        duration = float(info["duration_s"] or 0)
        wav = await asyncio.to_thread(ffmpeg.extract_audio, src, tmp / "audio.wav", duration)
        if spec == "faster_whisper":
            model = cfg.get("model") or "small"
            provider_label, integration_id = "faster_whisper", None
            # faster-whisper streams long audio itself; no chunking needed.
            t = await stt.transcribe_faster_whisper(wav, model, language, cfg)
            chunks = 1
        else:
            try:
                integ = resolve_integration(ctx.session, d.workspace_id, spec, STT_INTEGRATION_TYPES)
            except IntegrationError as e:
                raise EngineError(str(e)) from None
            model = cfg.get("model") or integ.get("model") or "whisper-1"
            provider_label, integration_id = integ.name, integ.id
            chunk_s = min(MAX_CHUNK_S, max(10.0, float(cfg.get("chunk_seconds") or MAX_CHUNK_S)))
            parts = await asyncio.to_thread(ffmpeg.split_audio, wav, tmp, duration, chunk_s)
            sem = asyncio.Semaphore(3)

            async def one(path: Path) -> Transcript:
                async with sem:
                    return await stt.transcribe_openai_compatible(path, integ.settings, model, language, diarize,
                                                                  integ.name)

            results = await asyncio.gather(*(one(p) for p, _ in parts))
            t = Transcript(language=next((r.language for r in results if r.language), None),
                           model=next((r.model for r in results if r.model), model))
            for (_, offset), r in zip(parts, results):
                for s in r.segments:
                    s.start, s.end = s.start + offset, s.end + offset
                    t.segments.append(s)
            chunks = len(parts)
        if duration:
            t.duration_s = duration
        for s in t.segments:
            s.end = max(s.start, min(s.end, t.duration_s or s.end))
        if diarize and not any(s.speaker for s in t.segments):
            warnings.append("Diarization requested but the provider returned no speaker labels.")
        if cfg.get("translate_to"):
            warnings.append("translate_to is not supported by the media engine yet — run the translation engine "
                            "on the transcript document model.")

        provider_info = {"provider": provider_label, "integration_id": integration_id, "model": t.model}
        tj = await ctx.save("media/transcript.json", to_json(t, provider_info), "transcript")
        srt = await ctx.save("media/transcript.srt", to_srt(t), "subtitles_srt", depends_on=[tj.id],
                             content_type="application/x-subrip")
        vtt = await ctx.save("media/transcript.vtt", to_vtt(t), "subtitles_vtt", depends_on=[tj.id],
                             content_type="text/vtt")
        txt = await ctx.save("media/transcript.txt", to_txt(t), "transcript_text", depends_on=[tj.id],
                             content_type="text/plain")
        model_meta = {"media": info, **provider_info}
        pdm = to_document_model(t, d.id, d.filename, d.content_type, model_meta,
                                float(cfg.get("page_seconds") or 60))
        dm = await ctx.save_document_model(pdm, depends_on=[tj.id])
        d.page_count = len(pdm.pages)
        return EngineResult(summary={
            "task": "transcribe", "duration_s": round(t.duration_s, 3), "segments": len(t.segments),
            "language": t.language, "words": t.words, "chunks": chunks, "pages": len(pdm.pages),
            "speakers": sorted({s.speaker for s in t.segments if s.speaker}),
            "provider": provider_label, "integration_id": integration_id, "model": t.model, "warnings": warnings,
        }, artifact_ids=[tj.id, srt.id, vtt.id, txt.id, dm.id])
