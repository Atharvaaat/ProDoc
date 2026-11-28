"""Transcript data + subtitle/text renderers + the transcript → Document Model mapping.

Transcript Document Model (so text engines like PII and translation can run on speech):
  * one Page per `page_seconds` window of the timeline (default 60 s), numbered from 1;
  * one Block (type "paragraph") per transcript segment, assigned to the window its start falls in;
  * coordinates are *time*: bbox = (start_s, 0, end_s, 1) in absolute seconds from the start of the media,
    page.width = the window's end time, page.height = 1, so every bbox lies inside its page;
  * page.unit is "s" when the schema supports it, else "pt" with page.metadata["time_unit"] = "s"
    (always set — consumers should check `time_unit` / `media_page`);
  * block.metadata = {start, end, speaker?, segment_id, source: "transcript", bbox_precision: "block"},
    page.metadata = {start, end, time_unit: "s", media_page: true}.
"""

from dataclasses import dataclass, field
from typing import Any, get_args

from prodoc.schemas.document_model import Block, DocumentModel, FileInfo, Page


@dataclass
class Segment:
    start: float
    end: float
    text: str
    speaker: str | None = None
    confidence: float | None = None

    def to_dict(self, i: int) -> dict[str, Any]:
        d: dict[str, Any] = {"id": i, "start": round(self.start, 3), "end": round(self.end, 3), "text": self.text}
        if self.speaker is not None:
            d["speaker"] = self.speaker
        if self.confidence is not None:
            d["confidence"] = round(self.confidence, 4)
        return d


@dataclass
class Transcript:
    segments: list[Segment] = field(default_factory=list)
    language: str | None = None
    duration_s: float = 0.0
    model: str | None = None

    @property
    def text(self) -> str:
        return " ".join(s.text for s in self.segments).strip()

    @property
    def words(self) -> int:
        return sum(len(s.text.split()) for s in self.segments)


def _ts(seconds: float, sep: str) -> str:
    ms = max(0, int(round(seconds * 1000)))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def srt_timestamp(seconds: float) -> str:
    return _ts(seconds, ",")


def vtt_timestamp(seconds: float) -> str:
    return _ts(seconds, ".")


def to_srt(t: Transcript) -> str:
    out = []
    for i, s in enumerate(t.segments, 1):
        text = f"[{s.speaker}] {s.text}" if s.speaker else s.text
        out.append(f"{i}\n{srt_timestamp(s.start)} --> {srt_timestamp(s.end)}\n{text}\n")
    return "\n".join(out)


def to_vtt(t: Transcript) -> str:
    out = ["WEBVTT\n"]
    for i, s in enumerate(t.segments, 1):
        text = f"<v {s.speaker}>{s.text}" if s.speaker else s.text
        out.append(f"{i}\n{vtt_timestamp(s.start)} --> {vtt_timestamp(s.end)}\n{text}\n")
    return "\n".join(out)


def to_txt(t: Transcript) -> str:
    lines = [f"[{_ts(s.start, '.')[:-4]}] " + (f"{s.speaker}: " if s.speaker else "") + s.text for s in t.segments]
    return "\n".join(lines) + ("\n" if lines else "")


def to_json(t: Transcript, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"language": t.language, "duration_s": round(t.duration_s, 3), "model": t.model,
            "segments": [s.to_dict(i) for i, s in enumerate(t.segments)], "text": t.text,
            "words": t.words, **(extra or {})}


def _time_unit() -> str:
    return "s" if "s" in get_args(Page.model_fields["unit"].annotation) else "pt"


def to_document_model(t: Transcript, document_id: str, filename: str, content_type: str,
                      metadata: dict[str, Any], page_seconds: float = 60.0) -> DocumentModel:
    page_seconds = max(1.0, float(page_seconds))
    unit = _time_unit()
    by_page: dict[int, list[tuple[int, Segment]]] = {}
    for i, s in enumerate(t.segments):
        by_page.setdefault(int(max(0.0, s.start) // page_seconds), []).append((i, s))
    end_of_media = max([t.duration_s] + [s.end for s in t.segments])
    pages = []
    for n in range(int(end_of_media // page_seconds) + 1 if t.segments else 0):
        start = n * page_seconds
        segs = by_page.get(n, [])
        end = max([min(start + page_seconds, end_of_media)] + [s.end for _, s in segs])
        blocks = [Block(
            block_id=f"p{n + 1}_s{i}", type="paragraph", text=s.text, bbox=(s.start, 0.0, s.end, 1.0),
            confidence=s.confidence,
            metadata={k: v for k, v in {"start": round(s.start, 3), "end": round(s.end, 3), "speaker": s.speaker,
                                        "segment_id": i, "source": "transcript", "bbox_precision": "block"}.items()
                      if v is not None},
        ) for i, s in segs]
        pages.append(Page(page_number=n + 1, width=round(end, 3), height=1.0, unit=unit, blocks=blocks,
                          metadata={"start": round(start, 3), "end": round(end, 3), "time_unit": "s",
                                    "media_page": True}))
    return DocumentModel(document_id=document_id, file=FileInfo(name=filename, type=content_type),
                         metadata={**metadata, "language": t.language, "transcript_model": t.model,
                                   "page_seconds": page_seconds}, pages=pages)
