"""Vision engine ("vision"): visual intelligence on images and PDF pages (plan §2, Module 6).

Tasks: detect (open-vocabulary objects, optional `labels`), faces (faces + ID documents, for privacy),
charts (charts/diagrams with summaries), describe (caption + facts per page) and extract_images (export
embedded PDF images; no model needed). Detections are reported in Document Model page units ("pt" for PDFs,
"px" for raster images) and drawn onto an annotated copy of the input.
"""

import asyncio
import colorsys
import csv
import hashlib
import io
import json
from collections import Counter
from dataclasses import dataclass
from typing import Any

import pymupdf
from PIL import Image, ImageDraw, ImageFont, ImageSequence
from sqlalchemy import select

from prodoc.engines.base import EngineError, EngineInfo, EngineResult, JobContext, ProcessingEngine
from prodoc.engines.extraction.engine import _open
from prodoc.engines.vision.providers import (
    AnthropicVision, OpenAICompatibleVision, VisionBackend, VisionImage, VisionOutput, YoloVision, yolo_installed,
)
from prodoc.integrations.credentials import IntegrationError, resolve_integration
from prodoc.models import Integration
from prodoc.schemas.document_model import DocumentModel

TASKS = ("detect", "describe", "extract_images", "faces", "charts")
DETECTION_TASKS = ("detect", "faces", "charts")
VLM_TYPES = {"anthropic", "openai_compatible"}
MAX_SIDE = 2000  # longest side sent to a model (boxes are resolution-independent)
FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


@dataclass
class PageSrc:
    image: VisionImage
    width: float      # page size in page units
    height: float
    unit: str
    scale: float      # page units per image pixel


def _load_pages(data: bytes, filename: str, kind: str, pages: set[int], dpi: int) -> list[PageSrc]:
    out = []
    if kind == "image":
        with Image.open(io.BytesIO(data)) as im:
            for i, frame in enumerate(ImageSequence.Iterator(im), 1):
                if pages and i not in pages:
                    continue
                f = frame.convert("RGB")
                W, H = f.size
                if max(W, H) > MAX_SIDE:
                    f.thumbnail((MAX_SIDE, MAX_SIDE))
                buf = io.BytesIO()
                f.save(buf, "PNG")
                out.append(PageSrc(VisionImage(buf.getvalue(), f.width, f.height, i), W, H, "px", W / f.width))
        return out
    doc = _open(data, filename)
    try:
        for page in doc:
            n = page.number + 1
            if pages and n not in pages:
                continue
            zoom = dpi / 72
            longest = max(page.rect.width, page.rect.height) or 1
            zoom = min(zoom, MAX_SIDE / longest)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            out.append(PageSrc(VisionImage(pix.tobytes("png"), pix.width, pix.height, n),
                               round(page.rect.width, 2), round(page.rect.height, 2), "pt",
                               page.rect.width / pix.width))
    finally:
        doc.close()
    return out


def _color(label: str) -> tuple[float, float, float]:
    h = int(hashlib.md5(label.lower().encode()).hexdigest()[:4], 16) / 0xFFFF
    return colorsys.hsv_to_rgb(h, 0.85, 0.85)


def _caption(o: dict[str, Any]) -> str:
    return o["label"] + (f" {o['confidence']:.0%}" if o.get("confidence") is not None else "")


def annotate_pdf(data: bytes, filename: str, pages: list[dict[str, Any]]) -> bytes:
    doc = _open(data, filename)
    for p in pages:
        page = doc[p["page_number"] - 1]
        m = page.derotation_matrix
        for o in p["objects"]:
            r = pymupdf.Rect(o["bbox"]) * m
            color = _color(o["label"])
            annot = page.add_rect_annot(r)
            annot.set_colors(stroke=color)
            annot.set_border(width=1.5)
            annot.set_info(title="ProDoc vision", subject=o["label"],
                           content=_caption(o) + (f" — {o['description']}" if o.get("description") else ""))
            annot.update()
            page.insert_text(pymupdf.Point(r.x0, max(r.y0 - 2, 7)), _caption(o), fontsize=7, color=color)
    out = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return out


def annotate_image(data: bytes, page_number: int, objects: list[dict[str, Any]]) -> bytes:
    with Image.open(io.BytesIO(data)) as im:
        im.seek(page_number - 1)
        img = im.convert("RGB")
    draw = ImageDraw.Draw(img)
    size = max(12, img.width // 80)
    try:
        font = ImageFont.truetype(FONT_PATH, size)
    except OSError:
        font = ImageFont.load_default()
    width = max(2, img.width // 400)
    for o in objects:
        color = tuple(int(c * 255) for c in _color(o["label"]))
        x0, y0, x1, y1 = o["bbox"]
        draw.rectangle([x0, y0, x1, y1], outline=color, width=width)
        text = _caption(o)
        tb = draw.textbbox((0, 0), text, font=font)
        ty = y0 - (tb[3] - tb[1]) - 4 if y0 - (tb[3] - tb[1]) - 4 >= 0 else y0
        draw.rectangle([x0, ty, x0 + tb[2] - tb[0] + 6, ty + tb[3] - tb[1] + 4], fill=color)
        draw.text((x0 + 3, ty + 2 - tb[1]), text, fill="white", font=font)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def extract_pdf_images(data: bytes, filename: str, pages: set[int], min_size: int) -> tuple[list[dict], list[str]]:
    """Embedded raster images → PNG, with page number and placement bbox (pt)."""
    doc = _open(data, filename)
    out, warnings = [], []
    try:
        for page in doc:
            n = page.number + 1
            if pages and n not in pages:
                continue
            k = 0
            for info in page.get_images(full=True):
                xref, smask = info[0], info[1]
                try:
                    pix = pymupdf.Pixmap(doc, xref)
                    if smask:
                        pix = pymupdf.Pixmap(pix, pymupdf.Pixmap(doc, smask))
                    if pix.colorspace is None or pix.colorspace.n not in (1, 3):
                        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                    if pix.width < min_size or pix.height < min_size:
                        continue
                    png = pix.tobytes("png")
                except Exception as e:  # odd colour spaces / broken streams: skip that image only
                    warnings.append(f"page {n}: image xref {xref} could not be exported ({e})")
                    continue
                rects = [tuple(round(v, 2) for v in r) for r in page.get_image_rects(xref)]
                k += 1
                out.append({"page_number": n, "index": k, "xref": xref, "png": png, "width": pix.width,
                            "height": pix.height, "bbox": rects[0] if rects else None, "bboxes": rects})
    finally:
        doc.close()
    return out, warnings


class VisionEngine(ProcessingEngine):
    info = EngineInfo(
        engine_id="vision",
        name="Visual Intelligence",
        version="0.1.0",
        description="Open-vocabulary object detection and counting, face/ID-document detection, chart & diagram "
                    "understanding, page/image descriptions and embedded-image export — with annotated output.",
        input_types=["pdf", "image"],
        output_types=["detections", "detections_table", "annotated_document", "descriptions",
                      "extracted_image", "images_manifest", "document_model"],
        capabilities=["object_detection", "object_counting", "face_detection", "chart_detection",
                      "graph_interpretation", "diagram_understanding", "image_description", "image_extraction",
                      "visual_annotation"],
        default_provider="auto",
        config_schema={
            "type": "object",
            "properties": {
                "task": {"enum": list(TASKS), "default": "detect"},
                "labels": {"type": "array", "items": {"type": "string"},
                           "description": "detect: object types to find, e.g. [\"transformer\", \"switch\"]. Empty = everything notable."},
                "pages": {"type": "array", "items": {"type": "integer"}, "description": "Limit to these pages (1-based)."},
                "dpi": {"type": "integer", "default": 150, "minimum": 36, "maximum": 400},
                "min_confidence": {"type": "number", "default": 0, "minimum": 0, "maximum": 1},
                "annotate": {"type": "boolean", "default": True},
                "min_image_size": {"type": "integer", "default": 16, "description": "extract_images: skip smaller images (px)."},
                "yolo_model": {"type": "string", "default": "yolov8n.pt"},
            },
        },
    )

    def get_capabilities(self) -> EngineInfo:
        info = self.info.model_copy()
        info.providers = [
            {"name": "auto", "description": "Workspace default Claude/OpenAI-compatible integration, else yolo (detect).",
             "available": True},
            {"name": "builtin", "description": "No model — extract_images only.", "available": True},
            {"name": "yolo", "description": "Local ultralytics YOLO, closed vocabulary (detect only). pip install ultralytics",
             "category": "local", "available": yolo_installed(), "requires_integration": False},
            {"name": "anthropic", "description": "Claude vision — pass an anthropic integration id.", "category": "vlm",
             "available": False, "requires_integration": True},
            {"name": "openai_compatible", "description": "Any vision model behind /chat/completions — pass the "
             "integration id.", "category": "vlm", "available": False, "requires_integration": True},
        ]
        return info

    def resolve_provider(self, requested: str | None) -> str:
        spec = requested or "auto"
        if spec in ("auto", "builtin") or spec.startswith("int_"):
            return spec
        if spec == "yolo":
            if not yolo_installed():
                raise EngineError("Provider 'yolo' is not installed on this deployment (pip install ultralytics).")
            return spec
        raise EngineError(f"Unknown provider '{spec}' for engine 'vision'. Use auto, builtin, yolo or an "
                          "anthropic / openai_compatible integration id.")

    def _backend(self, ctx: JobContext, task: str) -> tuple[VisionBackend, str, str | None]:
        spec = ctx.provider or "auto"
        ws = ctx.document.workspace_id
        if spec == "auto":
            integ = ctx.session.scalar(select(Integration).where(
                Integration.workspace_id == ws, Integration.enabled.is_(True), Integration.is_default.is_(True),
                Integration.provider_type.in_(VLM_TYPES)))
            if integ is not None:
                spec = integ.id
            elif task == "detect" and yolo_installed():
                spec = "yolo"
            else:
                raise EngineError(f"Task '{task}' needs a vision model: pass an anthropic or openai_compatible "
                                  "integration id as provider" + (" (or install ultralytics for yolo)." if task == "detect" else "."))
        if spec == "builtin":
            raise EngineError(f"Task '{task}' needs a vision model; 'builtin' only supports extract_images.")
        if spec == "yolo":
            return YoloVision(ctx.config.get("yolo_model") or "yolov8n.pt"), "yolo", None
        try:
            integ = resolve_integration(ctx.session, ws, spec, VLM_TYPES)
        except IntegrationError as e:
            raise EngineError(str(e)) from None
        cls = AnthropicVision if integ.provider_type == "anthropic" else OpenAICompatibleVision
        return cls(integ.settings, integ.name), integ.name, integ.id

    async def process(self, ctx: JobContext) -> EngineResult:
        cfg = ctx.config
        task = cfg.get("task") or "detect"
        if task not in TASKS:
            raise EngineError(f"Unknown task '{task}' (use one of: {', '.join(TASKS)}).")
        labels = [str(x).strip() for x in cfg.get("labels") or [] if str(x).strip()]
        pages = {int(p) for p in cfg.get("pages") or []}
        d = ctx.document
        data = await ctx.read_original()

        if task == "extract_images":
            return await self._extract_images(ctx, data, pages)

        backend, provider_label, integration_id = self._backend(ctx, task)
        dpi = int(cfg.get("dpi") or 150)
        srcs = await asyncio.to_thread(_load_pages, data, d.filename, d.kind, pages, dpi)
        if not srcs:
            raise EngineError("No pages to process (check `pages`).")
        sem = asyncio.Semaphore(4)

        async def one(src: PageSrc) -> VisionOutput:
            async with sem:
                return await backend.analyze(src.image, task, labels)

        results = await asyncio.gather(*(one(s) for s in srcs))
        model = next((r.model for r in results if r.model), None)
        usage: Counter = Counter()
        for r in results:
            usage.update({k: v for k, v in (r.usage or {}).items() if isinstance(v, (int, float))})
        provider_info = {"provider": provider_label, "integration_id": integration_id, "model": model}
        processed = [s.image.page_number for s in srcs]

        if task == "describe":
            descs = [{"page_number": s.image.page_number, **(r.description or {})} for s, r in zip(srcs, results)]
            art = await ctx.save("visual/descriptions.json", {"task": task, **provider_info, "pages": descs},
                                 "descriptions")
            ids = [art.id]
            dm = await self._enrich(ctx, {x["page_number"]: {"task": task, "caption": x.get("caption", ""),
                                                             "tags": x.get("tags", [])} for x in descs})
            if dm:
                ids.append(dm)
            return EngineResult(summary={"task": task, **provider_info, "pages_processed": processed,
                                         "descriptions": len(descs), "usage": dict(usage)}, artifact_ids=ids)

        min_conf = float(cfg.get("min_confidence") or 0)
        out_pages, total = [], Counter()
        for s, r in zip(srcs, results):
            objs = []
            for i, det in enumerate(r.detections):
                if det.confidence is not None and det.confidence < min_conf:
                    continue
                box = tuple(round(v * s.scale, 2) for v in det.bbox)
                objs.append({"id": f"p{s.image.page_number}_o{i}", "label": det.label,
                             "confidence": round(det.confidence, 4) if det.confidence is not None else None,
                             "bbox": box, "page_number": s.image.page_number, **det.extra})
            counts = Counter(o["label"] for o in objs)
            total.update(counts)
            out_pages.append({"page_number": s.image.page_number, "width": s.width, "height": s.height,
                              "unit": s.unit, "objects": objs, "counts": dict(counts)})
        report = {"task": task, "labels": labels, **provider_info, "counts": dict(total),
                  "total": sum(total.values()), "pages": out_pages}
        det_art = await ctx.save("visual/detections.json", report, "detections")
        ids = [det_art.id]
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["page_number", "label", "confidence", "x0", "y0", "x1", "y1", "unit", "details"])
        for p in out_pages:
            for o in p["objects"]:
                w.writerow([p["page_number"], o["label"], o["confidence"], *o["bbox"], p["unit"],
                            o.get("summary") or o.get("description") or o.get("title") or ""])
        ids.append((await ctx.save("visual/detections.csv", buf.getvalue(), "detections_table",
                                   depends_on=[det_art.id], content_type="text/csv")).id)
        if cfg.get("annotate", True):
            if d.kind == "pdf":
                pdf = await asyncio.to_thread(annotate_pdf, data, d.filename, out_pages)
                ids.append((await ctx.save("visual/annotated.pdf", pdf, "annotated_document",
                                           depends_on=[det_art.id], content_type="application/pdf")).id)
            else:
                for p in out_pages:
                    png = await asyncio.to_thread(annotate_image, data, p["page_number"], p["objects"])
                    path = ("visual/annotated.png" if p["page_number"] == 1
                            else f"visual/annotated-page-{p['page_number']:03d}.png")
                    ids.append((await ctx.save(path, png, "annotated_document", depends_on=[det_art.id],
                                               content_type="image/png",
                                               metadata={"page_number": p["page_number"]})).id)
        dm = await self._enrich(ctx, {p["page_number"]: {"task": task, "counts": p["counts"],
                                                         "objects": len(p["objects"])} for p in out_pages})
        if dm:
            ids.append(dm)
        return EngineResult(summary={"task": task, **provider_info, "labels": labels, "pages_processed": processed,
                                     "objects": sum(total.values()), "counts": dict(total), "usage": dict(usage)},
                            artifact_ids=ids)

    async def _extract_images(self, ctx: JobContext, data: bytes, pages: set[int]) -> EngineResult:
        if ctx.document.kind != "pdf":
            raise EngineError("extract_images needs a PDF (an image input is already a single image).")
        imgs, warnings = await asyncio.to_thread(extract_pdf_images, data, ctx.document.filename, pages,
                                                 int(ctx.config.get("min_image_size") or 16))
        manifest, ids = [], []
        for im in imgs:
            path = f"visual/images/page-{im['page_number']:03d}-img-{im['index']}.png"
            meta = {k: im[k] for k in ("page_number", "index", "xref", "width", "height", "bbox")}
            art = await ctx.save(path, im["png"], "extracted_image", content_type="image/png", metadata=meta)
            ids.append(art.id)
            manifest.append({**meta, "bboxes": im["bboxes"], "unit": "pt", "path": path, "artifact_id": art.id})
        man = await ctx.save("visual/images.json", {"task": "extract_images", "images": manifest},
                             "images_manifest", depends_on=ids)
        per_page = Counter(m["page_number"] for m in manifest)
        dm = await self._enrich(ctx, {n: {"task": "extract_images", "images": c} for n, c in per_page.items()})
        return EngineResult(summary={"task": "extract_images", "provider": "builtin", "images": len(manifest),
                                     "pages_with_images": sorted(per_page), "warnings": warnings},
                            artifact_ids=[man.id, *ids, *([dm] if dm else [])])

    async def _enrich(self, ctx: JobContext, by_page: dict[int, dict[str, Any]]) -> str | None:
        """Add page.metadata["vision"] to the latest Document Model, if there is one."""
        art = ctx.latest_artifact("document_model")
        if art is None or not by_page:
            return None
        model = DocumentModel.model_validate(json.loads(await ctx.artifacts.read(art)))
        hit = False
        for page in model.pages:
            if page.page_number in by_page:
                page.metadata["vision"] = by_page[page.page_number]
                hit = True
        if not hit:
            return None
        return (await ctx.save_document_model(model, depends_on=[art.id])).id
