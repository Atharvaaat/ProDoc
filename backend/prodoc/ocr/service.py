"""Resolve an OCR provider choice to something runnable, render pages, run them, and convert results
into Document Model blocks.

Provider spec (the job's `provider`):
  "native"            → no OCR
  "auto"              → workspace default OCR integration, else best installed local engine
  "<type>"            → a local engine with default settings (e.g. "rapidocr")
  "int_..."           → a configured integration (any type, incl. cloud OCR and VLMs)
"""

import asyncio
import io
import time
from dataclasses import dataclass
from typing import Any

import pymupdf
from sqlalchemy import select
from sqlalchemy.orm import Session

from prodoc.core.secrets import decrypt
from prodoc.models import Integration
from prodoc.ocr.base import OCRProvider, OCRResult, OCRUnavailable, PageImage
from prodoc.ocr.registry import PROVIDERS, first_installed_local, get_provider
from prodoc.schemas.document_model import Block, Word

BUILTIN_SPECS = {"auto", "native"}


@dataclass
class ResolvedOCR:
    provider: OCRProvider
    settings: dict[str, Any]
    integration_id: str | None = None
    label: str = ""

    def describe(self, model: str | None = None) -> dict[str, Any]:
        return {"provider": self.label, "provider_type": self.provider.type,
                "integration_id": self.integration_id, "model": model}


def validate_spec(spec: str | None) -> str:
    """Cheap, DB-free validation for enqueue time."""
    spec = spec or "auto"
    if spec in BUILTIN_SPECS or spec.startswith("int_"):
        return spec
    if spec not in PROVIDERS:
        raise OCRUnavailable(f"Unknown OCR provider '{spec}'. Use auto, native, a local engine "
                             f"({', '.join(t for t, p in PROVIDERS.items() if not p.requires_integration)}) "
                             "or an integration id.")
    p = PROVIDERS[spec]
    if p.requires_integration:
        raise OCRUnavailable(f"'{p.name}' needs credentials/endpoint — create an integration for it and "
                             "pass its id as the provider.")
    if not p.installed():
        raise OCRUnavailable(f"'{p.name}' is not installed on this deployment ({p.install_hint}).")
    return spec


def from_integration(integ: Integration) -> ResolvedOCR:
    provider = get_provider(integ.provider_type)
    if not provider.installed():
        raise OCRUnavailable(f"Integration '{integ.name}': {provider.name} is not installed ({provider.install_hint}).")
    settings = provider.resolve_settings(integ.settings or {}, decrypt(integ.secrets_ciphertext))
    return ResolvedOCR(provider, settings, integ.id, integ.name)


def resolve(session: Session, workspace_id: str, spec: str | None) -> ResolvedOCR | None:
    spec = validate_spec(spec)
    if spec == "native":
        return None
    if spec.startswith("int_"):
        integ = session.get(Integration, spec)
        if integ is None or integ.workspace_id != workspace_id:
            raise OCRUnavailable(f"Integration {spec} not found.")
        if not integ.enabled:
            raise OCRUnavailable(f"Integration '{integ.name}' is disabled.")
        return from_integration(integ)
    if spec == "auto":
        integ = session.scalar(select(Integration).where(
            Integration.workspace_id == workspace_id, Integration.kind == "ocr",
            Integration.enabled.is_(True), Integration.is_default.is_(True)))
        if integ is not None:
            return from_integration(integ)
        local = first_installed_local()
        if local is None:
            return None
        return ResolvedOCR(local, local.resolve_settings({}, {}), None, local.type)
    p = PROVIDERS[spec]
    return ResolvedOCR(p, p.resolve_settings({}, {}), None, p.type)


def render_page(page: "pymupdf.Page", zoom: float, language: str | None) -> PageImage:
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    return PageImage(pix.tobytes("png"), pix.width, pix.height, page.number + 1, language)


async def run_pages(resolved: ResolvedOCR, images: list[PageImage]) -> list[OCRResult]:
    sem = asyncio.Semaphore(max(1, resolved.provider.max_concurrency))

    async def one(img: PageImage) -> OCRResult:
        async with sem:
            return await resolved.provider.recognize(img, resolved.settings)

    return await asyncio.gather(*(one(i) for i in images))


def precision_for(result: OCRResult, has_box: bool) -> str:
    if not has_box:
        return "page"
    return {"word": "word", "line": "line", "block": "block", "page": "page"}[result.granularity]


def to_blocks(result: OCRResult, page_number: int, scale: float, page_w: float, page_h: float,
              provider_label: str) -> list[Block]:
    """OCR pixel boxes → page units (scale = page units per pixel)."""

    def s(b):
        return tuple(round(v * scale, 2) for v in b)

    blocks = []
    for i, ob in enumerate(result.blocks):
        bbox = s(ob.bbox) if ob.bbox else (0.0, 0.0, round(page_w, 2), round(page_h, 2))
        btype = ob.type if ob.type in ("heading", "table") else "paragraph"
        blocks.append(Block(
            block_id=f"p{page_number}_o{i}", type=btype, text=ob.text, bbox=bbox, confidence=ob.confidence,
            words=[Word(text=w.text, bbox=s(w.bbox)) for w in ob.words] if ob.bbox else [],
            rows=ob.rows,
            metadata={"source": "ocr", "ocr_provider": provider_label,
                      "bbox_precision": precision_for(result, ob.bbox is not None)},
        ))
    return blocks


def make_test_image(text: str = "ProDoc OCR test 4821") -> PageImage:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1000, 220), "white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 56)
    except OSError:
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 56)
        except OSError:
            font = ImageFont.load_default(size=56)
    draw.text((40, 70), text, fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return PageImage(buf.getvalue(), img.width, img.height, 1, None)


async def test_resolved(resolved: ResolvedOCR) -> dict[str, Any]:
    img = make_test_image()
    t0 = time.perf_counter()
    try:
        res = (await run_pages(resolved, [img]))[0]
    except Exception as e:  # report any failure as a test result, never a 500
        return {"ok": False, "message": f"{type(e).__name__}: {e}", "sample_text": "",
                "latency_ms": round((time.perf_counter() - t0) * 1000)}
    text = " ".join(b.text for b in res.blocks)
    ok = "4821" in text
    return {"ok": ok, "message": "Recognized the test text." if ok else "Provider responded but missed the test text.",
            "sample_text": text[:500], "latency_ms": round((time.perf_counter() - t0) * 1000), "model": res.model}
