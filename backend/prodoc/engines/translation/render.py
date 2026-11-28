"""Layout-preserving output: put translated text back where the source text was.

PDF: a white redaction over each translated block removes the source text (images and vector art are
kept — PDF_REDACT_IMAGE_NONE / LINE_ART_NONE), then `insert_htmlbox` lays the translation into the same
box, shrinking it to fit; MuPDF's HTML engine shapes non-Latin scripts and falls back to built-in Noto
fonts. Images: Pillow paints the box with the sampled background colour and draws wrapped text fitted
to the box (the approach of the legacy app's preserve_formatting, with wrapping and script-aware fonts).
"""

import html
import io
from collections import Counter
from dataclasses import dataclass

import pymupdf
from PIL import Image, ImageDraw, ImageFont, ImageSequence

from prodoc.engines.translation.fonts import font_for_text


@dataclass
class RenderItem:
    page_number: int
    bbox: tuple[float, float, float, float]   # Document Model units of that page
    text: str
    kind: str = "paragraph"                   # paragraph | heading | line | table
    rows: list[list[str]] | None = None       # translated table rows (OCR tables)
    font_size: float | None = None            # source font size in page units, when known
    keep_lines: bool = False                  # keep line breaks (lists, addresses) instead of reflowing


def _html_for(item: RenderItem, rtl: bool) -> str:
    if item.kind == "table" and item.rows:
        rows = "".join("<tr>" + "".join(f"<td>{html.escape(c or '')}</td>" for c in r) + "</tr>" for r in item.rows)
        return f"<table>{rows}</table>"
    text = item.text if item.keep_lines else " ".join(item.text.split())
    body = "<br>".join(html.escape(ln) for ln in text.split("\n"))
    tag = "b" if item.kind == "heading" else "span"
    return f'<p{" dir=rtl" if rtl else ""}><{tag}>{body}</{tag}></p>'


def _is_rtl(text: str) -> bool:
    return sum(1 for ch in text if "֐" <= ch <= "ࣿ") > len(text) * 0.3


def render_pdf(data: bytes, items: list[RenderItem], page_widths: dict[int, float]) -> tuple[bytes, int]:
    """`page_widths`: Document Model page width per page number, to map model units onto PDF points."""
    doc = pymupdf.open(stream=data, filetype="pdf")
    by_page: dict[int, list[RenderItem]] = {}
    for it in items:
        by_page.setdefault(it.page_number, []).append(it)
    placed = 0
    for n, its in by_page.items():
        if n < 1 or n > doc.page_count:
            continue
        page = doc[n - 1]
        k = page.rect.width / page_widths.get(n, page.rect.width) if page_widths.get(n) else 1.0
        rects = []
        for it in its:
            r = pymupdf.Rect(*(v * k for v in it.bbox)) * page.derotation_matrix
            r.normalize()
            rects.append(r)
            page.add_redact_annot(r, fill=(1, 1, 1))
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
        for it, r in zip(its, rects):
            size = (it.font_size or 0) * k
            if not size:
                lines = max(1, it.text.count("\n") + 1) if it.keep_lines else 1
                size = min(r.height / lines * 0.75, 14)
            css = (f"* {{font-family: sans-serif; font-size: {max(size, 4):.1f}pt; line-height: 1.15; "
                   "margin: 0; padding: 0; color: black;} "
                   "table {border-collapse: collapse; width: 100%;} td {border: 0.5pt solid #888; padding: 1pt;}")
            spare, _ = page.insert_htmlbox(r, _html_for(it, _is_rtl(it.text)), css=css, rotate=page.rotation)
            if spare >= 0:
                placed += 1
    out = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return out, placed


def _bg_color(img: Image.Image, box: tuple[int, int, int, int]):
    """Most common colour on the box's border — the background, rarely the glyphs."""
    x0, y0, x1, y1 = box
    W, H = img.size
    pts = []
    for t in range(9):
        x = x0 + (x1 - x0) * t // 8
        y = y0 + (y1 - y0) * t // 8
        pts += [(x, y0), (x, y1 - 1), (x0, y), (x1 - 1, y)]
    colors = [img.getpixel((min(max(px, 0), W - 1), min(max(py, 0), H - 1))) for px, py in pts]
    return Counter(colors).most_common(1)[0][0] if colors else (255, 255, 255)


def _font(path: str | None, size: int):
    if path:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, width: float) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        words = para.split(" ") if " " in para else list(para) if len(para) > 1 and not para.isascii() else [para]
        joiner = " " if " " in para else ""
        cur = ""
        for w in words:
            cand = f"{cur}{joiner}{w}" if cur else w
            if draw.textlength(cand, font=font) <= width or not cur:
                cur = cand
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


def draw_fitted(img: Image.Image, it: RenderItem) -> None:
    draw = ImageDraw.Draw(img)
    x0, y0, x1, y1 = (int(round(v)) for v in it.bbox)
    w, h = max(1, x1 - x0), max(1, y1 - y0)
    bg = _bg_color(img, (x0, y0, x1, y1))
    draw.rectangle([x0, y0, x1, y1], fill=bg)
    lum = sum(bg[:3]) / 3 if isinstance(bg, tuple) else bg
    fg = ((0, 0, 0) if lum > 127 else (255, 255, 255)) if img.mode == "RGB" else (0 if lum > 127 else 255)
    text = it.text if it.keep_lines or it.kind == "table" else " ".join(it.text.split())
    path = font_for_text(text, bold=it.kind == "heading")
    src_lines = max(1, it.text.count("\n") + 1)
    size = int(it.font_size) if it.font_size else max(8, int(h / src_lines * 0.8))
    size = min(size, h)
    while True:
        font = _font(path, size)
        lines = _wrap(draw, text, font, w)
        asc, desc = font.getmetrics() if hasattr(font, "getmetrics") else (size, 0)
        lh = (asc + desc) * 1.1
        if (lh * len(lines) <= h and all(draw.textlength(ln, font=font) <= w for ln in lines)) or size <= 6:
            break
        size = max(6, int(size * 0.9))
    y = y0 + max(0.0, (h - lh * len(lines)) / 2)
    for ln in lines:
        draw.text((x0, y), ln, font=font, fill=fg)
        y += lh


def render_image(data: bytes, items: list[RenderItem]) -> list[tuple[int, bytes]]:
    """Returns (page_number, PNG bytes) for every frame that received translations."""
    out = []
    with Image.open(io.BytesIO(data)) as im:
        frames = [f.copy() for f in ImageSequence.Iterator(im)]
    for n, frame in enumerate(frames, start=1):
        its = [i for i in items if i.page_number == n]
        if not its:
            continue
        img = frame.convert("RGB")
        for it in its:
            draw_fitted(img, it)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        out.append((n, buf.getvalue()))
    return out
