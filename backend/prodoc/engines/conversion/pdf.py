"""PDF outputs: searchable PDF (original page images + invisible OCR text layer), document → PDF via
PyMuPDF (images, e-books, text) and office → PDF via LibreOffice headless."""

import asyncio
import os
import shutil
import signal
import tempfile
from pathlib import Path

import pymupdf

from prodoc.core.filetypes import extension
from prodoc.engines.base import EngineError
from prodoc.engines.translation.fonts import font_for_text
from prodoc.schemas.document_model import Block, DocumentModel

_FONTS: dict[str, tuple[str, pymupdf.Font, str | None]] = {}


def _font_for(text: str) -> tuple[str, pymupdf.Font, str | None]:
    """(fontname, Font for measuring, fontfile) — Helvetica for Latin-1, an installed Unicode font otherwise."""
    if all(ord(c) < 256 for c in text):
        key = "helv"
        if key not in _FONTS:
            _FONTS[key] = ("helv", pymupdf.Font("helv"), None)
        return _FONTS[key]
    path = font_for_text(text)
    if path and path.lower().endswith((".ttf", ".otf")):
        key = path
        if key not in _FONTS:
            _FONTS[key] = (f"F{len(_FONTS)}", pymupdf.Font(fontfile=path), path)
        return _FONTS[key]
    if "cjk" not in _FONTS:
        _FONTS["cjk"] = ("china-s", pymupdf.Font("cjk"), None)
    return _FONTS["cjk"]


def _units(b: Block) -> list[tuple[str, tuple[float, float, float, float]]]:
    """(text, bbox) pieces of an OCR block: its words, or its lines spread evenly over the block box."""
    if b.words:
        return [(w.text, w.bbox) for w in b.words if w.text.strip()]
    lines = [ln for ln in b.text.split("\n") if ln.strip()]
    if b.type == "table" and b.rows:
        lines = [" ".join(c or "" for c in r) for r in b.rows]
    if not lines:
        return []
    x0, y0, x1, y1 = b.bbox
    h = (y1 - y0) / len(lines)
    return [(ln.strip(), (x0, y0 + i * h, x1, y0 + (i + 1) * h)) for i, ln in enumerate(lines)]


def to_pdf_document(data: bytes, filename: str) -> "pymupdf.Document":
    """Open anything PyMuPDF reads (images, XPS, EPUB, FB2, CBZ, TXT) and return it as a PDF document."""
    ext = extension(filename) or None
    try:
        src = pymupdf.open(stream=data, filetype=ext)
    except Exception as e:
        raise EngineError(f"Could not open {filename!r}: {e}") from e
    if src.is_pdf:
        return src
    pdf = pymupdf.open("pdf", src.convert_to_pdf())
    src.close()
    return pdf


def searchable_pdf(data: bytes, filename: str, model: DocumentModel) -> tuple[bytes, int, list[int]]:
    """Returns (pdf bytes, words added, page numbers that received an invisible text layer)."""
    doc = to_pdf_document(data, filename)
    by_num = {p.page_number: p for p in model.pages}
    words = 0
    touched: list[int] = []
    for page in doc:
        pm = by_num.get(page.number + 1)
        if pm is None or not pm.width:
            continue
        k = page.rect.width / pm.width  # model units (pt or px) → PDF points
        added = 0
        for b in pm.blocks:
            if b.type == "image" or b.metadata.get("source") == "text_layer" or not b.text.strip():
                continue
            for text, (x0, y0, x1, y1) in _units(b):
                x0, y0, x1, y1 = x0 * k, y0 * k, x1 * k, y1 * k
                h, w = y1 - y0, x1 - x0
                if h <= 0 or w <= 0:
                    continue
                fontname, font, fontfile = _font_for(text)
                fs = max(1.0, h / 1.15)
                tl = font.text_length(text, fontsize=fs)
                baseline = pymupdf.Point(x0, y1 - h * 0.2)
                morph = (baseline, pymupdf.Matrix(w / tl, 1)) if tl > 0 else None
                page.insert_text(baseline, text, fontsize=fs, fontname=fontname, fontfile=fontfile,
                                 render_mode=3, morph=morph)
                added += 1
        if added:
            words += added
            touched.append(page.number + 1)
    out = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return out, words, touched


def simple_pdf(data: bytes, filename: str) -> tuple[bytes, int]:
    doc = to_pdf_document(data, filename)
    n = doc.page_count
    out = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return out, n


def soffice_path() -> str | None:
    for cand in (os.environ.get("PRODOC_SOFFICE"), shutil.which("soffice"), shutil.which("libreoffice"),
                 "/usr/bin/soffice", "/usr/lib/libreoffice/program/soffice",
                 "/Applications/LibreOffice.app/Contents/MacOS/soffice"):
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


async def office_to_pdf(data: bytes, filename: str, timeout: float = 180) -> bytes:
    soffice = soffice_path()
    if soffice is None:
        raise EngineError("Office → PDF needs LibreOffice (soffice) installed on the server.")
    ext = extension(filename) or "bin"
    with tempfile.TemporaryDirectory(prefix="prodoc-soffice-") as tmp:
        tmpdir = Path(tmp)
        src = tmpdir / f"input.{ext}"  # fixed name: never pass user-controlled filenames to a shell tool
        src.write_bytes(data)
        outdir = tmpdir / "out"
        outdir.mkdir()
        profile = tmpdir / "profile"  # private profile → concurrent conversions don't fight over a lock
        cmd = [soffice, f"-env:UserInstallation={profile.as_uri()}", "--headless", "--invisible", "--norestore",
               "--nologo", "--nodefault", "--nolockcheck", "--convert-to", "pdf", "--outdir", str(outdir), str(src)]
        proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.PIPE, start_new_session=True,
                                                    env={**os.environ, "HOME": str(tmpdir)})
        try:
            _, err = await asyncio.wait_for(proc.communicate(), timeout)
        except asyncio.TimeoutError:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await proc.wait()
            raise EngineError(f"LibreOffice conversion timed out after {timeout:.0f}s.") from None
        pdf = outdir / "input.pdf"
        if proc.returncode != 0 or not pdf.exists():
            msg = (err or b"").decode(errors="replace").strip()[-300:]
            raise EngineError(f"LibreOffice could not convert {filename!r} (exit {proc.returncode}). {msg}".strip())
        return pdf.read_bytes()
