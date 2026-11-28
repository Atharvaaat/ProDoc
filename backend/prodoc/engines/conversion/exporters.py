"""Document Model → DOCX / Markdown / HTML / JSON / TXT / EPUB 3.

All exporters read the same reading-order view of the model (`ordered_blocks`): text-layer tables
replace the text blocks they cover (so table text isn't emitted twice), and heading levels come from
relative heading font sizes."""

import html
import io
import re
import uuid
import zipfile
from datetime import datetime, timezone
from typing import Any

from prodoc.engines.extraction.engine import to_markdown
from prodoc.schemas.document_model import Block, DocumentModel, Page

_XML_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def clean(s: str | None) -> str:
    return _XML_BAD.sub("", s or "")


def keep_lines(text: str) -> bool:
    lines = [ln for ln in text.split("\n") if ln.strip()]
    return len(lines) > 1 and sum(len(ln) for ln in lines) / len(lines) < 28


def flow(text: str) -> list[str]:
    """Lines to emit for a paragraph: reflowed into one line unless it looks like a list/address."""
    text = clean(text)
    return [ln for ln in text.split("\n")] if keep_lines(text) else [" ".join(text.split())]


def _inside(b: Block, t: Block) -> bool:
    cx, cy = (b.bbox[0] + b.bbox[2]) / 2, (b.bbox[1] + b.bbox[3]) / 2
    return t.bbox[0] <= cx <= t.bbox[2] and t.bbox[1] <= cy <= t.bbox[3]


def ordered_blocks(page: Page, include_tables: bool = True) -> list[Block]:
    layer_tables = [b for b in page.blocks if b.type == "table" and b.metadata.get("source") == "text_layer" and b.rows]
    out: list[Block] = []
    placed: set[str] = set()
    for b in page.blocks:
        if b.type == "table":
            if any(b is t for t in layer_tables):
                continue
            if include_tables and b.rows:
                out.append(b)
            elif b.text.strip():  # no rows / tables off → keep the text
                out.append(b.model_copy(update={"type": "paragraph", "rows": None}))
            continue
        if include_tables and b.type != "image":
            t = next((t for t in layer_tables if _inside(b, t)), None)
            if t is not None:
                if t.block_id not in placed:
                    out.append(t)
                    placed.add(t.block_id)
                continue
        out.append(b)
    if include_tables:
        for t in layer_tables:  # tables whose text wasn't in any block: insert by vertical position
            if t.block_id not in placed:
                i = next((i for i, b in enumerate(out) if b.bbox[1] > t.bbox[1]), len(out))
                out.insert(i, t)
    return out


def heading_levels(model: DocumentModel) -> dict[float, int]:
    sizes = sorted({round(float(b.metadata.get("font_size") or 0), 1) for p in model.pages for b in p.blocks
                    if b.type == "heading"}, reverse=True)
    return {s: min(i + 1, 3) for i, s in enumerate(sizes)}


def level_of(b: Block, levels: dict[float, int]) -> int:
    return levels.get(round(float(b.metadata.get("font_size") or 0), 1), 1)


def title_of(model: DocumentModel) -> str:
    t = model.metadata.get("title")
    if t:
        return str(t)
    name = model.file.name
    return name.rsplit(".", 1)[0] if "." in name else name


def rows_of(b: Block) -> list[list[str]]:
    rows = [[clean(c).replace("\n", " ") if c else "" for c in r] for r in (b.rows or [])]
    n = max((len(r) for r in rows), default=0)
    return [r + [""] * (n - len(r)) for r in rows]


# ---------------------------------------------------------------- Markdown / JSON / TXT

def export_markdown(model: DocumentModel, include_tables: bool = True, **_: Any) -> bytes:
    view = model.model_copy(update={"pages": [p.model_copy(update={"blocks": ordered_blocks(p, include_tables)})
                                              for p in model.pages]})
    return to_markdown(view).encode()


def export_json(model: DocumentModel, **_: Any) -> bytes:
    return model.model_dump_json(indent=2).encode()


def export_txt(model: DocumentModel, include_tables: bool = True, include_page_breaks: bool = True, **_: Any) -> bytes:
    pages = []
    for p in model.pages:
        parts = []
        for b in ordered_blocks(p, include_tables):
            if b.type == "image":
                continue
            if b.type == "table" and b.rows:
                parts.append("\n".join("\t".join(r) for r in rows_of(b)))
            elif b.text.strip():
                parts.append(clean(b.text))
        pages.append("\n\n".join(parts))
    return (("\n\f\n" if include_page_breaks else "\n\n").join(pages) + "\n").encode()


# ---------------------------------------------------------------- HTML / EPUB (shared body markup)

def _esc(s: str) -> str:
    return html.escape(clean(s), quote=True)


def _table_html(b: Block) -> str:
    rows = rows_of(b)
    if not rows:
        return ""
    head, *body = rows
    th = "".join(f"<th>{_esc(c)}</th>" for c in head)
    tb = "".join("<tr>" + "".join(f"<td>{_esc(c)}</td>" for c in r) + "</tr>" for r in body)
    return f"<table>\n<thead><tr>{th}</tr></thead>\n<tbody>{tb}</tbody>\n</table>"


def page_body(page: Page, include_tables: bool, levels: dict[float, int], xhtml: bool = False) -> list[str]:
    br = "<br/>" if xhtml else "<br>"
    out = []
    for b in ordered_blocks(page, include_tables):
        if b.type == "image":
            continue
        if b.type == "table" and b.rows:
            out.append(_table_html(b))
        elif b.type == "heading":
            lv = level_of(b, levels) + 1  # h1 is the document title
            out.append(f"<h{lv}>{_esc(' '.join(b.text.split()))}</h{lv}>")
        elif b.text.strip():
            out.append(f"<p>{br.join(_esc(ln) for ln in flow(b.text))}</p>")
    return out


CSS = """body { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; line-height: 1.5; max-width: 50em;
  margin: 2em auto; padding: 0 1em; color: #1a1a1a; }
table { border-collapse: collapse; margin: 1em 0; }
th, td { border: 1px solid #999; padding: .25em .5em; text-align: left; vertical-align: top; }
th { background: #f2f2f2; }
section.page { margin-bottom: 2em; }
"""


def export_html(model: DocumentModel, include_tables: bool = True, include_page_breaks: bool = True,
                language: str = "en", **_: Any) -> bytes:
    levels = heading_levels(model)
    css = CSS + ("@media print { section.page { break-after: page; } }\n" if include_page_breaks else "")
    sections = []
    for p in model.pages:
        body = "\n".join(page_body(p, include_tables, levels))
        sections.append(f'<section class="page" id="page-{p.page_number}" data-page="{p.page_number}">\n{body}\n</section>')
    title = _esc(title_of(model))
    doc = (f'<!DOCTYPE html>\n<html lang="{_esc(language)}">\n<head>\n<meta charset="utf-8">\n'
           f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
           f'<meta name="generator" content="ProDoc">\n<title>{title}</title>\n<style>\n{css}</style>\n</head>\n'
           f'<body>\n<article>\n<h1>{title}</h1>\n' + "\n".join(sections) + "\n</article>\n</body>\n</html>\n")
    return doc.encode()


def _xhtml(title: str, lang: str, body: str, extra_ns: str = "") -> str:
    return ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
            f'<html xmlns="http://www.w3.org/1999/xhtml"{extra_ns} xml:lang="{lang}" lang="{lang}">\n'
            f'<head>\n<meta charset="utf-8"/>\n<title>{title}</title>\n'
            '<link rel="stylesheet" type="text/css" href="style.css"/>\n</head>\n'
            f"<body>\n{body}\n</body>\n</html>\n")


def export_epub(model: DocumentModel, include_tables: bool = True, language: str = "en", **_: Any) -> bytes:
    levels = heading_levels(model)
    lang = _esc(language)
    title = _esc(title_of(model))
    ident = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, 'prodoc:' + model.document_id)}"
    modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    pages = model.pages or [Page(page_number=1, width=0, height=0)]

    chapters = []
    for i, p in enumerate(pages):
        name = f"page-{p.page_number:04d}.xhtml"
        body = page_body(p, include_tables, levels, xhtml=True)
        if i == 0:
            body.insert(0, f"<h1>{title}</h1>")
        first_heading = next((' '.join(b.text.split()) for b in p.blocks if b.type == "heading" and b.text.strip()), None)
        label = _esc(first_heading) if first_heading else f"Page {p.page_number}"
        section = f'<section id="page-{p.page_number}" epub:type="chapter">\n' + "\n".join(body) + "\n</section>"
        chapters.append((name, label, _xhtml(f"{title} — {p.page_number}", lang, section,
                                             ' xmlns:epub="http://www.idpf.org/2007/ops"')))

    nav_items = "\n".join(f'<li><a href="{n}">{lbl}</a></li>' for n, lbl, _ in chapters)
    nav = _xhtml(title, lang, f'<nav epub:type="toc" id="toc">\n<h1>Contents</h1>\n<ol>\n{nav_items}\n</ol>\n</nav>',
                 ' xmlns:epub="http://www.idpf.org/2007/ops"')
    manifest = "\n".join(f'<item id="p{i}" href="{n}" media-type="application/xhtml+xml"/>'
                         for i, (n, _, _) in enumerate(chapters))
    spine = "\n".join(f'<itemref idref="p{i}"/>' for i in range(len(chapters)))
    author = model.metadata.get("author")
    opf = f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid" xml:lang="{lang}">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:identifier id="uid">{ident}</dc:identifier>
<dc:title>{title}</dc:title>
<dc:language>{lang}</dc:language>
{f'<dc:creator>{_esc(str(author))}</dc:creator>' if author else ''}
<meta property="dcterms:modified">{modified}</meta>
</metadata>
<manifest>
<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
<item id="css" href="style.css" media-type="text/css"/>
{manifest}
</manifest>
<spine>
{spine}
</spine>
</package>
"""
    container = """<?xml version="1.0" encoding="utf-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles>
<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
</rootfiles>
</container>
"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", container, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/content.opf", opf, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/nav.xhtml", nav, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/style.css", CSS, compress_type=zipfile.ZIP_DEFLATED)
        for name, _, content in chapters:
            z.writestr(f"OEBPS/{name}", content, compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()


# ---------------------------------------------------------------- DOCX

def export_docx(model: DocumentModel, include_tables: bool = True, include_page_breaks: bool = True,
                images: dict[str, bytes] | None = None, **_: Any) -> bytes:
    """`images`: block_id → PNG bytes for image regions (cropped from the original by the caller)."""
    try:
        import docx
        from docx.enum.text import WD_BREAK
        from docx.shared import Pt
    except ImportError:
        from prodoc.engines.base import EngineError

        raise EngineError("DOCX export needs python-docx (pip install -e '.[convert]').") from None

    levels = heading_levels(model)
    d = docx.Document()
    d.core_properties.title = clean(title_of(model))[:255]
    if model.metadata.get("author"):
        d.core_properties.author = clean(str(model.metadata["author"]))[:255]
    d.add_heading(clean(title_of(model)), level=0)
    section = d.sections[0]
    usable = section.page_width - section.left_margin - section.right_margin
    for i, p in enumerate(model.pages):
        if i and include_page_breaks:
            d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        for b in ordered_blocks(p, include_tables):
            if b.type == "image":
                png = (images or {}).get(b.block_id)
                if png:
                    w_frac = (b.bbox[2] - b.bbox[0]) / p.width if p.width else 1
                    d.add_picture(io.BytesIO(png), width=int(usable * max(0.05, min(1.0, w_frac))))
                continue
            if b.type == "table" and b.rows:
                rows = rows_of(b)
                if not rows or not rows[0]:
                    continue
                t = d.add_table(rows=len(rows), cols=len(rows[0]))
                t.style = "Table Grid"
                for r_i, r in enumerate(rows):
                    for c_i, val in enumerate(r):
                        t.cell(r_i, c_i).text = val
                        if r_i == 0:
                            for run in t.cell(r_i, c_i).paragraphs[0].runs:
                                run.bold = True
                d.add_paragraph()
            elif b.type == "heading":
                d.add_heading(clean(" ".join(b.text.split())), level=level_of(b, levels))
            elif b.text.strip():
                para = d.add_paragraph()
                for j, ln in enumerate(flow(b.text)):
                    if j:
                        para.runs[-1].add_break()  # line break inside the paragraph (lists, addresses)
                    para.add_run(ln)
                fs = b.metadata.get("font_size")
                if fs and 6 <= fs <= 72:
                    for run in para.runs:
                        run.font.size = Pt(round(float(fs)))
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
