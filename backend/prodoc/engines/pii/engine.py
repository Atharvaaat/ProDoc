"""PII detection engine: finds sensitive entities and anchors each to page + word boxes so the
UI can highlight them for human review before redaction (plan §4 workflow)."""

from collections import Counter

from prodoc.engines.base import EngineInfo, EngineResult, JobContext, ProcessingEngine, Provider
from prodoc.engines.pii.recognizers import RECOGNIZERS, find_pii
from prodoc.schemas.document_model import BBox, Block, DocumentModel, Entity


class RegexProvider(Provider):
    name = "patterns"
    description = "Validated pattern recognizers (Luhn, Verhoeff, IBAN mod-97, context scoring). Offline."


def _union(boxes: list[BBox]) -> BBox:
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def merge_line_boxes(boxes: list[BBox]) -> list[BBox]:
    """Merge horizontally adjacent word boxes on the same line so gaps between words are covered too."""
    merged: list[BBox] = []
    for b in boxes:
        if merged:
            m = merged[-1]
            overlap = min(m[3], b[3]) - max(m[1], b[1])
            if overlap > 0.5 * min(m[3] - m[1], b[3] - b[1]) and b[0] >= m[0]:
                merged[-1] = _union([m, b])
                continue
        merged.append(b)
    return merged


def detect_in_block(block: Block, page_number: int, entity_types, min_score, start_index: int) -> list[Entity]:
    precision = block.metadata.get("bbox_precision", "word")
    if not block.words or precision != "word":
        # No exact word geometry (VLM / line-level OCR): match on the text, anchor to the whole block.
        return [Entity(entity_id=f"pii_{start_index + i:05d}", type=m.entity_type, text=m.text,
                       page_number=page_number, block_id=block.block_id, bbox=block.bbox, boxes=[block.bbox],
                       confidence=m.score, source=m.source, precision=precision)
                for i, m in enumerate(find_pii(" ".join(block.text.split()), entity_types, min_score))]
    # Rebuild the block text from words so character offsets map back to word boxes exactly.
    text_parts, offsets, pos = [], [], 0
    for w in block.words:
        offsets.append((pos, pos + len(w.text)))
        text_parts.append(w.text)
        pos += len(w.text) + 1
    text = " ".join(text_parts)
    out = []
    for i, m in enumerate(find_pii(text, entity_types, min_score)):
        hit = [block.words[j].bbox for j, (s, e) in enumerate(offsets) if s < m.end and m.start < e]
        if not hit:
            continue
        boxes = merge_line_boxes(hit)
        out.append(Entity(
            entity_id=f"pii_{start_index + i:05d}", type=m.entity_type, text=m.text,
            page_number=page_number, block_id=block.block_id, bbox=_union(boxes), boxes=boxes,
            confidence=m.score, source=m.source,
        ))
    return out


def detect(model: DocumentModel, entity_types: set[str] | None, min_score: float) -> list[Entity]:
    entities: list[Entity] = []
    for page in model.pages:
        for block in page.blocks:
            if block.type == "image":
                continue
            if block.type == "table" and block.metadata.get("source") == "text_layer":
                continue  # text-layer table cells are already covered by their underlying text blocks
            entities += detect_in_block(block, page.page_number, entity_types, min_score, len(entities))
    return entities


class PIIEngine(ProcessingEngine):
    info = EngineInfo(
        engine_id="pii",
        name="PII Detection",
        version="0.1.0",
        description="Detect personal, government-ID and financial data; anchors every hit to its page and location.",
        input_types=["pdf", "image", "ebook", "text", "audio", "video"],  # audio/video: on the transcript
        output_types=["pii_report", "document_model"],
        capabilities=["pii_detection", "government_id_detection", "financial_data_detection"],
        default_provider="patterns",
        requires=["ocr"],
        config_schema={
            "type": "object",
            "properties": {
                "entity_types": {"type": "array", "items": {"enum": sorted({r.entity_type for r in RECOGNIZERS})}},
                "min_confidence": {"type": "number", "default": 0.5},
            },
        },
    )
    providers = {"patterns": RegexProvider()}

    async def process(self, ctx: JobContext) -> EngineResult:
        model, dm_art = await ctx.load_document_model()
        types = set(ctx.config.get("entity_types") or []) or None
        entities = detect(model, types, float(ctx.config.get("min_confidence", 0.5)))

        # Enrich the canonical model: replace previous PII entities, keep others.
        model.entities = [e for e in model.entities if not e.entity_id.startswith("pii_")] + entities
        new_dm = await ctx.save_document_model(model, depends_on=[dm_art.id])
        counts = dict(Counter(e.type for e in entities))
        report = {
            "document_id": ctx.document.id,
            "entity_count": len(entities),
            "counts_by_type": counts,
            "pages_with_pii": sorted({e.page_number for e in entities}),
            "entities": [e.model_dump(mode="json") for e in entities],
        }
        rep = await ctx.save("privacy/pii-report.json", report, "pii_report", depends_on=[new_dm.id])
        return EngineResult(summary={"entity_count": len(entities), "counts_by_type": counts},
                            artifact_ids=[new_dm.id, rep.id])
