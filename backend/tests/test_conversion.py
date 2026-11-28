import io
import json
import zipfile
from xml.etree import ElementTree as ET

import httpx
import pymupdf
import pytest
from PIL import Image, ImageDraw, ImageFont

from prodoc.engines.conversion.pdf import soffice_path

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
needs_soffice = pytest.mark.skipif(soffice_path() is None, reason="LibreOffice not installed")


def upload(client, data, name, ctype="application/pdf"):
    r = client.post("/api/v1/documents", files={"file": (name, data, ctype)})
    assert r.status_code == 201, r.text
    return r.json()


def run(client, drain, engine, doc_id, **body):
    job = client.post(f"/api/v1/process/{engine}", json={"document_id": doc_id, **body})
    assert job.status_code == 202, job.text
    drain()
    return client.get(f"/api/v1/jobs/{job.json()['id']}").json()


def convert(client, drain, doc_id, fmt, **cfg):
    j = run(client, drain, "convert", doc_id, config={"format": fmt, **cfg})
    assert j["status"] == "completed", j["error"]
    art = client.get(f"/api/v1/jobs/{j['id']}/result").json()["artifacts"][0]
    data = client.get(art["download_url"]).content
    return j["result"], art, data


@pytest.fixture
def ocr_doc(client, drain, pdf_bytes):
    doc = upload(client, pdf_bytes, "Tax Invoice.pdf")
    assert run(client, drain, "ocr", doc["id"], provider="native")["status"] == "completed"
    return doc


def test_registered(client):
    e = next(e for e in client.get("/api/v1/engines").json() if e["engine_id"] == "convert")
    assert "office" in e["input_types"] and set(e["config_schema"]["properties"]["format"]["enum"]) == {
        "docx", "markdown", "html", "json", "epub", "txt", "searchable_pdf", "pdf"}


def test_docx(client, drain, ocr_doc):
    import docx

    res, art, data = convert(client, drain, ocr_doc["id"], "docx")
    assert art["path"] == "conversion/Tax_Invoice.docx" and art["artifact_type"] == "conversion"
    assert art["content_type"] == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert res["format"] == "docx" and res["pages"] == 2 and res["size_bytes"] == len(data)
    d = docx.Document(io.BytesIO(data))
    styles = [(p.style.name, p.text) for p in d.paragraphs]
    assert ("Title", "Tax Invoice") in styles and ("Heading 1", "TAX INVOICE") in styles
    assert any("PAN: ABCPE1234F" in t for _, t in styles)
    assert len(d.tables) == 1
    t = d.tables[0]
    assert [c.text for c in t.rows[0].cells] == ["Item", "Qty", "Price"] and t.cell(2, 2).text == "600.00"
    assert 'w:br w:type="page"' in d.element.xml
    # table text not duplicated as paragraphs
    assert not any(t == "Widget 2 400.00" or "Widget" in t for _, t in styles)

    _, _, data = convert(client, drain, ocr_doc["id"], "docx", include_tables=False, include_page_breaks=False)
    d = docx.Document(io.BytesIO(data))
    assert not d.tables and 'w:type="page"' not in d.element.xml
    assert any("Widget" in p.text for p in d.paragraphs)


def test_markdown_html_json_txt(client, drain, ocr_doc):
    res, art, md = convert(client, drain, ocr_doc["id"], "markdown")
    md = md.decode()
    assert art["path"] == "conversion/Tax_Invoice.md" and art["content_type"].startswith("text/markdown")
    assert "## TAX INVOICE" in md and "| Item | Qty | Price |" in md and md.count("Widget") == 1

    _, art, html = convert(client, drain, ocr_doc["id"], "html", language="en")
    html = html.decode()
    assert art["content_type"].startswith("text/html") and html.startswith("<!DOCTYPE html>")
    assert '<html lang="en">' in html and "<h1>Tax Invoice</h1>" in html and "<h2>TAX INVOICE</h2>" in html
    assert "<th>Item</th>" in html and "<td>Widget</td>" in html and 'id="page-2"' in html
    assert "jane.example@example.com" in html and "break-after: page" in html

    _, art, js = convert(client, drain, ocr_doc["id"], "json")
    model = json.loads(js)
    assert art["path"] == "conversion/Tax_Invoice.json" and len(model["pages"]) == 2 and model["document_id"] == ocr_doc["id"]

    _, art, txt = convert(client, drain, ocr_doc["id"], "txt")
    txt = txt.decode()
    assert "TAX INVOICE" in txt and "\f" in txt and "Widget\t2\t400.00" in txt


def test_html_escapes(client, drain):
    doc = upload(client, b"<script>alert(1)</script> & friends\n", "x.txt", "text/plain")
    assert run(client, drain, "ocr", doc["id"], provider="native")["status"] == "completed"
    _, _, html = convert(client, drain, doc["id"], "html")
    assert b"<script>" not in html and b"&lt;script&gt;alert(1)&lt;/script&gt; &amp; friends" in html


def test_epub_structure(client, drain, ocr_doc):
    res, art, data = convert(client, drain, ocr_doc["id"], "epub")
    assert art["path"] == "conversion/Tax_Invoice.epub" and art["content_type"] == "application/epub+zip"
    z = zipfile.ZipFile(io.BytesIO(data))
    first = z.infolist()[0]
    assert first.filename == "mimetype" and first.compress_type == zipfile.ZIP_STORED
    assert z.read("mimetype") == b"application/epub+zip"
    ns = {"c": "urn:oasis:names:tc:opendocument:xmlns:container", "o": "http://www.idpf.org/2007/opf",
          "dc": "http://purl.org/dc/elements/1.1/"}
    root = ET.fromstring(z.read("META-INF/container.xml")).find(".//c:rootfile", ns).get("full-path")
    assert root == "OEBPS/content.opf"
    opf = ET.fromstring(z.read(root))
    assert opf.get("version") == "3.0"
    assert opf.find(".//dc:title", ns).text == "Tax Invoice" and opf.find(".//dc:language", ns).text == "en"
    assert opf.find(".//dc:identifier", ns).text.startswith("urn:uuid:")
    items = {i.get("id"): i for i in opf.find("o:manifest", ns)}
    assert items["nav"].get("properties") == "nav"
    spine = [i.get("idref") for i in opf.find("o:spine", ns)]
    assert len(spine) == 2
    for idref in spine:  # every spine item exists and is well-formed XHTML
        ET.fromstring(z.read("OEBPS/" + items[idref].get("href")))
    page1 = z.read("OEBPS/" + items[spine[0]].get("href")).decode()
    assert "<h2>TAX INVOICE</h2>" in page1 and "<td>Gadget</td>" in page1
    nav = z.read("OEBPS/nav.xhtml").decode()
    ET.fromstring(nav)
    assert 'epub:type="toc"' in nav and "page-0001.xhtml" in nav and "page-0002.xhtml" in nav


@pytest.fixture
def mock_vlm(monkeypatch):
    """OpenAI-compatible VLM OCR stub returning two lines at known normalized boxes."""
    real = httpx.AsyncClient
    blocks = [{"type": "paragraph", "text": "SCANNED HELLO", "bbox": {"x0": 100, "y0": 100, "x1": 600, "y1": 160}},
              {"type": "paragraph", "text": "Total 1180.00", "bbox": {"x0": 100, "y0": 300, "x1": 500, "y1": 360}}]

    def handler(req):
        return httpx.Response(200, json={"model": "vlm", "choices": [
            {"message": {"content": json.dumps({"blocks": blocks})}, "finish_reason": "stop"}]})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))


def scanned_png() -> bytes:
    img = Image.new("RGB", (1000, 800), "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 50)
    d.text((100, 85), "SCANNED HELLO", fill="black", font=f)
    d.text((100, 245), "Total 1180.00", fill="black", font=f)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


@pytest.mark.parametrize("as_pdf", [False, True])
def test_searchable_pdf(client, drain, mock_vlm, as_pdf):
    png = scanned_png()
    if as_pdf:
        doc = pymupdf.open()
        page = doc.new_page(width=600, height=480)
        page.insert_image(page.rect, stream=png)
        doc = upload(client, doc.tobytes(), "scan.pdf")
    else:
        doc = upload(client, png, "scan.png", "image/png")
    integ = client.post("/api/v1/integrations", json={"provider_type": "openai_compatible", "name": "vlm",
                                                       "settings": {"base_url": "http://v/v1", "model": "vlm"}}).json()
    assert run(client, drain, "ocr", doc["id"], provider=integ["id"])["status"] == "completed"
    res, art, data = convert(client, drain, doc["id"], "searchable_pdf")
    assert art["path"] == "conversion/scan-searchable.pdf" and art["content_type"] == "application/pdf"
    assert res["words_added"] == 4 and res["pages_with_ocr_text"] == [1] and res["pages"] == 1
    out = pymupdf.open(stream=data, filetype="pdf")
    page = out[0]
    assert page.get_images()  # original raster kept
    text = page.get_text()
    assert "SCANNED" in text and "HELLO" in text and "1180.00" in text
    hits = page.search_for("1180.00")
    assert hits
    # the invisible word sits where the VLM said the line was (2nd half of the line box, lower area)
    W, H = page.rect.width, page.rect.height
    assert 0.1 * W < hits[0].x0 < 0.5 * W and 0.28 * H < hits[0].y0 < 0.4 * H
    # invisible: rendering the page is unchanged by the text layer
    trace = page.get_texttrace()
    assert trace and all(t["type"] == 3 for t in trace)  # render mode 3 = invisible text


def test_image_and_text_to_pdf(client, drain):
    doc = upload(client, scanned_png(), "photo.png", "image/png")
    res, art, data = convert(client, drain, doc["id"], "pdf")  # no OCR needed
    assert art["path"] == "conversion/photo.pdf" and res["converter"] == "pymupdf" and res["pages"] == 1
    assert pymupdf.open(stream=data, filetype="pdf")[0].get_images()


def test_invalid_combinations(client, drain, pdf_bytes):
    doc = upload(client, pdf_bytes, "a.pdf")
    j = run(client, drain, "convert", doc["id"], config={"format": "pdf"})
    assert j["status"] == "failed" and "already a PDF" in j["error"]
    j = run(client, drain, "convert", doc["id"], config={"format": "rtf"})
    assert j["status"] == "failed" and "format" in j["error"]
    j = run(client, drain, "convert", doc["id"], config={"format": "docx"})
    assert j["status"] == "failed" and "ocr" in j["error"]


@needs_soffice
def test_office_to_pdf_libreoffice(client, drain):
    import docx

    d = docx.Document()
    d.add_heading("Quarterly Report", level=1)
    d.add_paragraph("Revenue grew 42 percent in Q3.")
    buf = io.BytesIO()
    d.save(buf)
    ctype = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    doc = upload(client, buf.getvalue(), "report.docx", ctype)
    res, art, data = convert(client, drain, doc["id"], "pdf")
    assert art["path"] == "conversion/report.pdf" and art["content_type"] == "application/pdf"
    assert res["converter"] == "libreoffice" and res["pages"] == 1
    text = pymupdf.open(stream=data, filetype="pdf")[0].get_text()
    assert "Quarterly Report" in text and "Revenue grew 42 percent" in text

    j = run(client, drain, "convert", doc["id"], config={"format": "docx"})
    assert j["status"] == "failed" and "only be converted to 'pdf'" in j["error"]
