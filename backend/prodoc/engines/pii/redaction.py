"""Redaction engine. Removes the underlying content (text, vector graphics, image pixels) —
not just a black rectangle drawn on top — then re-extracts to verify nothing leaked (plan §4)."""

import asyncio
import io
import json
import re

import pymupdf
from PIL import Image, ImageDraw

from prodoc.engines.base import EngineError, EngineInfo, EngineResult, JobContext, ProcessingEngine
from prodoc.engines.pii.recognizers import RECOGNIZERS
from prodoc.schemas.document_model import Entity


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s)


def redact_pdf(data: bytes, entities: list[Entity], fill) -> tuple[bytes, list[str]]:
    doc = pymupdf.open(stream=data, filetype="pdf")
    for e in entities:
        page = doc[e.page_number - 1]
        for box in e.boxes or [e.bbox]:
            page.add_redact_annot(pymupdf.Rect(box), fill=fill)
    for page in doc:
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS)
    # Metadata and XMP can carry PII too.
    doc.set_metadata({})
    doc.del_xml_metadata()
    out = doc.tobytes(garbage=4, deflate=True, clean=True)
    doc.close()

    check = pymupdf.open(stream=out, filetype="pdf")
    remaining = _norm("".join(p.get_text() for p in check))
    check.close()
    leaked = [e.entity_id for e in entities if _norm(e.text) in remaining]
    return out, leaked


def redact_image(data: bytes, entities: list[Entity], fill) -> bytes:
    img = Image.open(io.BytesIO(data))
    fmt = img.format or "PNG"
    img = img.convert("RGB")
    draw = ImageDraw.Draw(img)
    color = tuple(int(c * 255) for c in fill)
    for e in entities:
        for b in e.boxes or [e.bbox]:
            draw.rectangle([b[0] - 1, b[1] - 1, b[2] + 1, b[3] + 1], fill=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG" if fmt not in ("JPEG", "PNG", "TIFF", "WEBP") else fmt)  # EXIF dropped
    return buf.getvalue()


class RedactionEngine(ProcessingEngine):
    info = EngineInfo(
        engine_id="redact",
        name="Redaction",
        version="0.1.0",
        description="Permanently remove reviewed PII from a PDF or image and verify the output.",
        input_types=["pdf", "image"],
        output_types=["redacted_document"],
        capabilities=["redaction", "metadata_scrubbing", "redaction_verification"],
        requires=["pii"],
        config_schema={
            "type": "object",
            "properties": {
                "entity_ids": {"type": "array", "items": {"type": "string"},
                               "description": "Approved entities to redact (human review). Default: all."},
                "exclude_entity_ids": {"type": "array", "items": {"type": "string"}},
                "entity_types": {"type": "array", "items": {"enum": sorted({r.entity_type for r in RECOGNIZERS})}},
                "fill": {"type": "array", "items": {"type": "number"}, "default": [0, 0, 0]},
            },
        },
    )

    async def process(self, ctx: JobContext) -> EngineResult:
        report_art = ctx.latest_artifact("pii_report")
        if report_art is None:
            raise EngineError("No PII detection results for this document — run the 'pii' engine first.")
        report = json.loads(await ctx.artifacts.read(report_art))
        entities = [Entity.model_validate(e) for e in report["entities"]]
        cfg = ctx.config
        if cfg.get("entity_ids") is not None:
            wanted = set(cfg["entity_ids"])
            entities = [e for e in entities if e.entity_id in wanted]
        if cfg.get("exclude_entity_ids"):
            entities = [e for e in entities if e.entity_id not in set(cfg["exclude_entity_ids"])]
        if cfg.get("entity_types"):
            entities = [e for e in entities if e.type in set(cfg["entity_types"])]
        fill = tuple(cfg.get("fill", (0, 0, 0)))

        data = await ctx.read_original()
        leaked: list[str] = []
        if ctx.document.kind == "pdf":
            out, leaked = await asyncio.to_thread(redact_pdf, data, entities, fill)
            path = "privacy/redacted.pdf"
        else:
            out = await asyncio.to_thread(redact_image, data, entities, fill)
            path = "privacy/redacted.png"
        if leaked:
            raise EngineError(f"Redaction verification failed: {len(leaked)} entities still present ({leaked[:5]}).")

        art = await ctx.save(path, out, "redacted_document", depends_on=[report_art.id], metadata={
            "redacted_entity_ids": [e.entity_id for e in entities],
            "verified": ctx.document.kind == "pdf",
        })
        return EngineResult(summary={"redacted": len(entities), "verified": ctx.document.kind == "pdf"},
                            artifact_ids=[art.id])
