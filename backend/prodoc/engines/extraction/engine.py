"""Extraction engine ("ocr"): builds the ProDoc Document Model from a file.

Pass 1 (always): the embedded text layer via PyMuPDF — exact text, word boxes, headings, tables,
image regions and metadata. Pass 2 (OCR): pages without a text layer (mode "fallback") or every page
(mode "force") go through the chosen OCR provider — a local engine, a cloud OCR API or a VLM —
see prodoc/ocr. The provider is the job's `provider`: auto | native | <local engine> | <integration id>.
"""

import asyncio
import io
import statistics
from typing import Any

import pymupdf

from prodoc.core.config import get_settings
from prodoc.core.filetypes import extension, kind_for
from prodoc.engines.base import EngineError, EngineInfo, EngineResult, JobContext, ProcessingEngine
from prodoc.ocr import service as ocr
from prodoc.ocr.base import OCRProviderError, OCRUnavailable
from prodoc.ocr.registry import catalog
from prodoc.schemas.document_model import Block, DocumentModel, FileInfo, Page, Word


def _rect(r) -> tuple[float, float, float, float]:
    return (round(r[0], 2), round(r[1], 2), round(r[2], 2), round(r[3], 2))


def _open(data: bytes, filename: str) -> "pymupdf.Document":
    try:
        doc = pymupdf.open(stream=data, filetype=extension(filename) or None)
    except Exception as e:
        raise EngineError(f"Could not open {filename!r}: {e}") from e
    if doc.needs_pass:
        raise EngineError("Document is password-protected.")
    return doc


def _raster_widths(data: bytes) -> list[int]:
    from PIL import Image, ImageSequence

    with Image.open(io.BytesIO(data)) as im:
        return [f.size[0] for f in ImageSequence.Iterator(im)]


def _page_scale(doc, page, is_raster: bool, widths: list[int]) -> float:
    """Document Model units per PyMuPDF point: 1 for PDFs (pt), pixels-per-point for raster images."""
    if is_raster and page.rect.width:
        return widths[min(page.number, len(widths) - 1)] / page.rect.width
    return 1.0


def _extract_native(data: bytes, filename: str, document_id: str, content_type: str, *,
                    detect_tables: bool) -> DocumentModel:
    doc = _open(data, filename)
    is_raster = kind_for(filename) == "image"
    widths = _raster_widths(data) if is_raster else []
    raw: list[tuple[Any, list, list, float]] = []
    sizes: list[float] = []
    for page in doc:
        scale = _page_scale(doc, page, is_raster, widths)
        words = [] if is_raster else page.get_text("words", sort=True)
        blocks = page.get_text("dict")["blocks"]
        for b in blocks:
            for line in b.get("lines", []):
                sizes += [sp["size"] for sp in line["spans"] if sp["text"].strip()]
        raw.append((page, words, blocks, scale))

    median_size = statistics.median(sizes) if sizes else 0.0
    pages: list[Page] = []
    for page, words, blocks, scale in raw:
        def s(r):
            return _rect([v * scale for v in r])

        n = page.number + 1
        by_block: dict[int, list] = {}
        for w in words:
            by_block.setdefault(w[5], []).append(w)
        out: list[Block] = []
        for i, b in enumerate(blocks):
            bid = f"p{n}_b{i}"
            if b["type"] == 1:
                if not is_raster:  # a raster input *is* one big image; don't report it as a region
                    out.append(Block(block_id=bid, type="image", bbox=s(b["bbox"]),
                                     metadata={"width": b.get("width"), "height": b.get("height")}))
                continue
            bwords = by_block.get(b["number"], [])
            if not bwords:
                continue
            lines: dict[int, list[str]] = {}
            for w in bwords:
                lines.setdefault(w[6], []).append(w[4])
            text = "\n".join(" ".join(ws) for ws in lines.values())
            spans = [sp for ln in b.get("lines", []) for sp in ln["spans"] if sp["text"].strip()]
            max_size = max((sp["size"] for sp in spans), default=0)
            is_heading = bool(median_size) and max_size >= 1.3 * median_size and len(text) < 200
            out.append(Block(
                block_id=bid, type="heading" if is_heading else "paragraph", text=text,
                bbox=s(b["bbox"]), confidence=1.0,
                words=[Word(text=w[4], bbox=s(w[:4])) for w in bwords],
                metadata={"font_size": round(max_size, 1), "source": "text_layer", "bbox_precision": "word"},
            ))
        if detect_tables and not is_raster:
            try:
                tables = page.find_tables().tables
            except Exception:
                tables = []
            for t_i, tab in enumerate(tables):
                rows = tab.extract()
                if len(rows) < 2:
                    continue
                out.append(Block(block_id=f"p{n}_t{t_i}", type="table", bbox=s(tab.bbox), rows=rows,
                                 text="\n".join(" | ".join(c or "" for c in r) for r in rows),
                                 metadata={"source": "text_layer", "bbox_precision": "block"}))
        pages.append(Page(
            page_number=n, width=round(page.rect.width * scale, 2), height=round(page.rect.height * scale, 2),
            unit="px" if is_raster else "pt", blocks=out, needs_ocr=not any(b.words for b in out),
            metadata={"rotation": page.rotation},
        ))
    meta = {k: v for k, v in (doc.metadata or {}).items() if v}
    meta["page_count"] = doc.page_count
    doc.close()
    return DocumentModel(document_id=document_id, file=FileInfo(name=filename, type=content_type),
                         metadata=meta, pages=pages)


def _render(data: bytes, filename: str, page_numbers: list[int], dpi: int, language: str | None):
    """Render pages for OCR. Returns (PageImage, units-per-pixel) per page."""
    doc = _open(data, filename)
    is_raster = kind_for(filename) == "image"
    widths = _raster_widths(data) if is_raster else []
    out = []
    for n in page_numbers:
        page = doc[n - 1]
        scale = _page_scale(doc, page, is_raster, widths)
        # raster: render at native resolution; PDF: render at `dpi`
        zoom = scale if is_raster else dpi / 72
        img = ocr.render_page(page, zoom, language)
        out.append((img, (page.rect.width * scale) / img.width))
    doc.close()
    return out


def to_markdown(model: DocumentModel) -> str:
    parts = [f"# {model.metadata.get('title') or model.file.name}\n"]
    for p in model.pages:
        parts.append(f"\n<!-- page {p.page_number} -->\n")
        for b in p.blocks:
            if b.type == "heading":
                parts.append(f"## {b.text.replace(chr(10), ' ')}\n")
            elif b.type == "table" and b.rows:
                head, *body = b.rows
                cell = lambda c: (c or "").replace("\n", " ").replace("|", "\\|")  # noqa: E731
                parts.append("| " + " | ".join(cell(c) for c in head) + " |")
                parts.append("|" + "---|" * len(head))
                parts += ["| " + " | ".join(cell(c) for c in r) + " |" for r in body]
                parts.append("")
            elif b.type == "paragraph":
                parts.append(b.text.replace("\n", " ") + "\n")
    return "\n".join(parts)


class ExtractionEngine(ProcessingEngine):
    info = EngineInfo(
        engine_id="ocr",
        name="OCR & Extraction",
        version="0.2.0",
        description="Text, layout, headings, tables, image regions and metadata with page + bbox for every block. "
                    "OCR via local engines, cloud OCR APIs or vision-language models.",
        input_types=["pdf", "image", "ebook", "text"],
        output_types=["document_model", "markdown", "tables_json"],
        capabilities=["text_extraction", "layout_detection", "table_extraction", "image_region_detection",
                      "metadata_extraction", "ocr", "handwriting_recognition", "vlm_ocr"],
        default_provider="auto",
        config_schema={
            "type": "object",
            "properties": {
                "ocr_mode": {"enum": ["fallback", "force"], "default": "fallback",
                             "description": "fallback: OCR only pages without a text layer; force: OCR every page."},
                "dpi": {"type": "integer", "default": 200, "minimum": 72, "maximum": 600},
                "language": {"type": "string", "description": "OCR language hint, e.g. eng, hin, en"},
                "pages": {"type": "array", "items": {"type": "integer"}, "description": "Limit OCR to these pages."},
                "tables": {"type": "boolean", "default": True},
            },
        },
    )

    def get_capabilities(self) -> EngineInfo:
        info = self.info.model_copy()
        info.providers = [
            {"name": p["type"], "description": p["description"], "category": p["category"],
             "available": p["installed"] and not p["requires_integration"],
             "requires_integration": p["requires_integration"]}
            for p in catalog()
        ]
        return info

    def resolve_provider(self, requested: str | None) -> str:
        try:
            return ocr.validate_spec(requested)
        except OCRUnavailable as e:
            raise EngineError(str(e)) from None

    async def process(self, ctx: JobContext) -> EngineResult:
        cfg = ctx.config
        data = await ctx.read_original()
        d = ctx.document
        model = await asyncio.to_thread(_extract_native, data, d.filename, d.id, d.content_type,
                                        detect_tables=cfg.get("tables", True))
        warnings: list[str] = []
        ocr_summary: dict[str, Any] = {}

        mode = cfg.get("ocr_mode", "fallback")
        only = set(cfg.get("pages") or [])
        targets = [p.page_number for p in model.pages
                   if (mode == "force" or p.needs_ocr) and (not only or p.page_number in only)]
        try:
            resolved = ocr.resolve(ctx.session, d.workspace_id, ctx.provider)
        except OCRUnavailable as e:
            raise EngineError(str(e)) from None
        if targets and resolved is None and (ctx.provider or "auto") == "auto":
            warnings.append(f"{len(targets)} page(s) have no text layer and no OCR provider is installed or "
                            "configured — install a local engine or add an OCR integration.")
        if targets and resolved is not None:
            dpi = int(cfg.get("dpi") or get_settings().ocr_dpi)
            rendered = await asyncio.to_thread(_render, data, d.filename, targets, dpi, cfg.get("language"))
            try:
                results = await ocr.run_pages(resolved, [img for img, _ in rendered])
            except (OCRUnavailable, OCRProviderError) as e:
                raise EngineError(str(e)) from None
            by_num = {p.page_number: p for p in model.pages}
            for (img, scale), res in zip(rendered, results):
                page = by_num[img.page_number]
                new_blocks = ocr.to_blocks(res, page.page_number, scale, page.width, page.height, resolved.label)
                keep = [b for b in page.blocks if b.type == "image"] if mode == "force" else page.blocks
                page.blocks = keep + new_blocks
                page.needs_ocr = not any(b.text for b in page.blocks)
                page.metadata["ocr"] = {**resolved.describe(res.model), "dpi": dpi, "usage": res.usage,
                                        "granularity": res.granularity}
            ocr_summary = {"provider": resolved.label, "provider_type": resolved.provider.type,
                           "integration_id": resolved.integration_id, "pages_ocred": targets}

        d.page_count = len(model.pages)
        d.metadata_ = {**(d.metadata_ or {}), **{k: v for k, v in model.metadata.items() if k != "page_count"}}
        dm = await ctx.save_document_model(model)
        md = await ctx.save("extracted/extracted-text.md", to_markdown(model), "markdown",
                            depends_on=[dm.id], content_type="text/markdown")
        tables = [{"page_number": p.page_number, "block_id": b.block_id, "bbox": b.bbox, "rows": b.rows}
                  for p in model.pages for b in p.blocks if b.type == "table"]
        ids = [dm.id, md.id]
        if tables:
            ids.append((await ctx.save("extracted/tables.json", tables, "tables", depends_on=[dm.id])).id)
        return EngineResult(summary={
            "pages": len(model.pages),
            "blocks": sum(len(p.blocks) for p in model.pages),
            "words": sum(len(b.words) for p in model.pages for b in p.blocks),
            "tables": len(tables),
            "pages_needing_ocr": [p.page_number for p in model.pages if p.needs_ocr],
            "ocr": ocr_summary or None,
            "warnings": warnings,
        }, artifact_ids=ids)
