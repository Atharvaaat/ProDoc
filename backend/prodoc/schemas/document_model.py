"""ProDoc Document Model (PDM) — the canonical representation every engine reads and enriches.

Coordinates: each page declares its `unit` ("pt" for PDF-native pages, "px" for raster images),
and every bbox is [x0, y0, x1, y1] in that unit with the origin at the top-left. This keeps
every extraction traceable to its original page and location (product principle #2).
"""

from typing import Any, Literal

from pydantic import BaseModel, Field

BBox = tuple[float, float, float, float]


class Word(BaseModel):
    text: str
    bbox: BBox


class Block(BaseModel):
    block_id: str
    type: Literal["paragraph", "heading", "table", "image", "line"] = "paragraph"
    text: str = ""
    bbox: BBox
    confidence: float | None = None
    words: list[Word] = Field(default_factory=list)
    rows: list[list[str | None]] | None = None  # for type == "table"
    metadata: dict[str, Any] = Field(default_factory=dict)


class Page(BaseModel):
    page_number: int
    width: float
    height: float
    unit: Literal["pt", "px", "s"] = "pt"  # "s": time-based pages (audio/video transcripts)
    blocks: list[Block] = Field(default_factory=list)
    needs_ocr: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class Entity(BaseModel):
    """A detected entity (PII, named entity...) anchored to its source locations."""

    entity_id: str
    type: str
    text: str
    page_number: int
    block_id: str
    bbox: BBox
    boxes: list[BBox] = Field(default_factory=list)  # per-word boxes, for precise redaction
    confidence: float = 1.0
    source: str = ""  # recognizer / provider name
    # Geometry precision of `boxes`: "word" (exact) or coarser ("line"/"block"/"page") when the OCR
    # provider gave no word boxes — redaction then covers the whole region, erring on the safe side.
    precision: str = "word"


class FileInfo(BaseModel):
    name: str
    type: str


class ProcessingRecord(BaseModel):
    """Reproducibility (principle #7): who touched this model, with which version and config."""

    engine_id: str
    engine_version: str
    provider: str
    job_id: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class DocumentModel(BaseModel):
    document_id: str
    file: FileInfo
    metadata: dict[str, Any] = Field(default_factory=dict)
    pages: list[Page] = Field(default_factory=list)
    entities: list[Entity] = Field(default_factory=list)
    classification: dict[str, Any] | None = None
    processing: list[ProcessingRecord] = Field(default_factory=list)

    def full_text(self) -> str:
        return "\n\n".join(b.text for p in self.pages for b in p.blocks if b.text)
