"""Conversion & export engine ("convert"), plan §2 Modules 5 and 8.

From the Document Model: docx, markdown, html, json, txt, epub, searchable_pdf.
From the original file: pdf (office documents via LibreOffice headless; images / e-books / text via PyMuPDF).
Every output is stored as artifact conversion/<stem>.<ext> (searchable PDF: conversion/<stem>-searchable.pdf).
"""

import asyncio
import re
from pathlib import PurePath

import pymupdf

from prodoc.engines.base import EngineError, EngineInfo, EngineResult, JobContext, ProcessingEngine
from prodoc.engines.conversion import exporters
from prodoc.engines.conversion.pdf import office_to_pdf, searchable_pdf, simple_pdf, soffice_path
from prodoc.schemas.document_model import DocumentModel

FORMATS: dict[str, tuple[str, str]] = {  # format → (extension, content type)
    "docx": ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    "markdown": ("md", "text/markdown"),
    "html": ("html", "text/html"),
    "json": ("json", "application/json"),
    "epub": ("epub", "application/epub+zip"),
    "txt": ("txt", "text/plain"),
    "searchable_pdf": ("pdf", "application/pdf"),
    "pdf": ("pdf", "application/pdf"),
}
MODEL_EXPORTERS = {
    "docx": exporters.export_docx, "markdown": exporters.export_markdown, "html": exporters.export_html,
    "json": exporters.export_json, "epub": exporters.export_epub, "txt": exporters.export_txt,
}


def _stem(filename: str) -> str:
    s = re.sub(r"[^\w.-]+", "_", PurePath(filename).stem).strip("._")
    return s[:100] or "document"


def _crop_images(data: bytes, model: DocumentModel) -> dict[str, bytes]:
    """PNG crops of the image regions of a PDF, for embedding into DOCX."""
    out: dict[str, bytes] = {}
    doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        for p in model.pages:
            if p.page_number > doc.page_count:
                continue
            page = doc[p.page_number - 1]
            k = page.rect.width / p.width if p.width else 1
            for b in p.blocks:
                if b.type != "image":
                    continue
                r = pymupdf.Rect(*(v * k for v in b.bbox)) & page.rect
                if r.is_empty or r.width < 4 or r.height < 4:
                    continue
                out[b.block_id] = page.get_pixmap(clip=r, dpi=150).tobytes("png")
    finally:
        doc.close()
    return out


class ConversionEngine(ProcessingEngine):
    info = EngineInfo(
        engine_id="convert",
        name="Conversion & Export",
        version="0.1.0",
        description="Export to DOCX, Markdown, HTML, JSON, EPUB, plain text or a searchable PDF; "
                    "convert office documents (DOCX, XLSX, PPTX, ODT, RTF, DOC) to PDF.",
        input_types=["pdf", "image", "ebook", "text", "office"],
        output_types=["conversion"],
        capabilities=["pdf_to_docx", "pdf_to_markdown", "pdf_to_html", "pdf_to_json", "pdf_to_epub",
                      "pdf_to_text", "searchable_pdf", "office_to_pdf", "image_to_pdf"],
        requires=["ocr"],
        config_schema={
            "type": "object",
            "required": ["format"],
            "properties": {
                "format": {"enum": list(FORMATS),
                           "description": "pdf = office/image/e-book → PDF (no OCR needed); all others read the "
                                          "document model (run 'ocr' first). Office files support only pdf."},
                "include_tables": {"type": "boolean", "default": True,
                                   "description": "Emit detected tables as real tables (else as text)."},
                "include_page_breaks": {"type": "boolean", "default": True,
                                        "description": "Page breaks between source pages (docx, html print, txt)."},
                "include_images": {"type": "boolean", "default": True,
                                   "description": "Embed image regions in DOCX (PDF inputs)."},
                "language": {"type": "string", "description": "Content language tag for HTML/EPUB (default en)."},
            },
        },
    )

    def get_capabilities(self) -> EngineInfo:
        info = self.info.model_copy()
        info.providers = [{"name": "libreoffice", "description": "Office → PDF via LibreOffice headless.",
                           "available": soffice_path() is not None}]
        return info

    async def process(self, ctx: JobContext) -> EngineResult:
        cfg = ctx.config
        fmt = str(cfg.get("format") or "").strip().lower()
        if fmt == "md":
            fmt = "markdown"
        if fmt not in FORMATS:
            raise EngineError(f"config.format must be one of: {', '.join(FORMATS)}.")
        d = ctx.document
        kind = d.kind
        ext, ctype = FORMATS[fmt]
        stem = _stem(d.filename)
        warnings: list[str] = []
        extra: dict = {}
        depends: list[str] = []

        if kind == "office" and fmt != "pdf":
            raise EngineError(f"Office documents can only be converted to 'pdf' (requested '{fmt}'). "
                              "Convert to PDF first, then process that PDF.")
        if fmt == "pdf":
            if kind == "pdf":
                raise EngineError("The document is already a PDF; use format 'searchable_pdf' to add an OCR text layer.")
            data = await ctx.read_original()
            if kind == "office":
                out = await office_to_pdf(data, d.filename)
                extra["converter"] = "libreoffice"
                with pymupdf.open(stream=out, filetype="pdf") as check:
                    pages = check.page_count
            else:
                out, pages = await asyncio.to_thread(simple_pdf, data, d.filename)
                extra["converter"] = "pymupdf"
            path = f"conversion/{stem}.pdf"
        else:
            model, dm_art = await ctx.load_document_model()
            depends = [dm_art.id]
            pages = len(model.pages)
            opts = {"include_tables": bool(cfg.get("include_tables", True)),
                    "include_page_breaks": bool(cfg.get("include_page_breaks", True)),
                    "language": str(cfg.get("language") or model.metadata.get("language") or "en")}
            if fmt == "searchable_pdf":
                if kind not in ("pdf", "image"):
                    raise EngineError("searchable_pdf needs a PDF or image input.")
                data = await ctx.read_original()
                out, words, touched = await asyncio.to_thread(searchable_pdf, data, d.filename, model)
                if not words:
                    warnings.append("No OCR'd text to add: the pages already have a text layer or were not OCR'd "
                                    "(run 'ocr' with ocr_mode 'force' or an OCR provider).")
                extra.update({"words_added": words, "pages_with_ocr_text": touched})
                path = f"conversion/{stem}-searchable.pdf"
            else:
                if fmt == "docx" and cfg.get("include_images", True) and kind == "pdf":
                    data = await ctx.read_original()
                    opts["images"] = await asyncio.to_thread(_crop_images, data, model)
                    extra["images_embedded"] = len(opts["images"])
                out = await asyncio.to_thread(MODEL_EXPORTERS[fmt], model, **opts)
                path = f"conversion/{stem}.{ext}"

        art = await ctx.save(path, out, "conversion", depends_on=depends, content_type=ctype,
                             metadata={"format": fmt, "pages": pages})
        return EngineResult(summary={
            "format": fmt, "path": art.path, "artifact_id": art.id, "content_type": ctype,
            "size_bytes": len(out), "pages": pages, **extra, "warnings": warnings,
        }, artifact_ids=[art.id])
