import io

import pymupdf

from tests.conftest import AADHAAR


def upload(client, data, name="invoice.pdf", **form):
    return client.post("/api/v1/documents", files={"file": (name, data, "application/pdf")}, data=form)


def test_upload_dedup_and_preview(client, pdf_bytes):
    r = upload(client, pdf_bytes)
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["kind"] == "pdf" and doc["checksum"].startswith("sha256:")
    dup = upload(client, pdf_bytes, name="copy.pdf")
    assert dup.status_code == 200 and dup.json()["duplicate"] and dup.json()["id"] == doc["id"]
    p = client.get(f"/api/v1/documents/{doc['id']}/preview?page=1")
    assert p.status_code == 200 and p.content[:4] == b"\x89PNG"
    assert client.get(f"/api/v1/documents/{doc['id']}/preview?page=9").status_code == 404
    assert client.get(f"/api/v1/documents/{doc['id']}/content").content == pdf_bytes


def test_rejects_unsupported_and_cross_workspace(client, pdf_bytes):
    assert client.post("/api/v1/documents", files={"file": ("x.exe", b"MZ", "application/octet-stream")}).status_code == 415
    doc = upload(client, pdf_bytes).json()
    assert client.get(f"/api/v1/documents/{doc['id']}", headers={"X-Workspace-Id": "other"}).status_code == 404


def test_pii_requires_model_and_unknown_engine(client, pdf_bytes, drain):
    doc = upload(client, pdf_bytes).json()
    assert client.post("/api/v1/process/nope", json={"document_id": doc["id"]}).status_code == 422
    job = client.post("/api/v1/process/pii", json={"document_id": doc["id"]}).json()
    drain()
    j = client.get(f"/api/v1/jobs/{job['id']}").json()
    assert j["status"] == "failed" and "run the 'ocr' engine first" in j["error"]
    assert j["attempts"] == 1  # EngineError is permanent, not retried


def test_secure_document_template_end_to_end(client, pdf_bytes, drain):
    doc = upload(client, pdf_bytes, template="secure_document").json()
    assert doc["execution_id"]
    drain()
    ex = client.get(f"/api/v1/executions/{doc['execution_id']}").json()
    assert ex["status"] == "completed", [(j["engine_id"], j["error"]) for j in ex["jobs"]]

    model = client.get(f"/api/v1/documents/{doc['id']}/model").json()
    assert len(model["pages"]) == 2
    blocks = model["pages"][0]["blocks"]
    assert any(b["type"] == "heading" and "TAX INVOICE" in b["text"] for b in blocks)
    assert any(b["type"] == "table" and b["rows"][0] == ["Item", "Qty", "Price"] for b in blocks)
    assert model["classification"]["label"] == "invoice"
    assert [p["engine_id"] for p in model["processing"]] == ["ocr", "classify", "pii"]

    types = {e["type"]: e for e in model["entities"]}
    assert {"EMAIL", "PHONE", "CREDIT_CARD", "AADHAAR", "PAN"} <= set(types)
    assert types["AADHAAR"]["text"] == AADHAAR
    assert any(e["page_number"] == 2 and e["text"] == "billing@example.org" for e in model["entities"])
    # bbox anchors to the real location on the page
    email_box = types["EMAIL"]["bbox"]
    assert 72 <= email_box[0] < 400 and 0 < email_box[1] < 200

    d = client.get(f"/api/v1/documents/{doc['id']}").json()
    assert d["doc_type"] == "invoice" and d["page_count"] == 2

    arts = {a["artifact_type"]: a for a in client.get(f"/api/v1/documents/{doc['id']}/artifacts").json()}
    assert {"document_model", "markdown", "tables", "pii_report", "classification", "redacted_document"} <= set(arts)
    red = client.get(arts["redacted_document"]["download_url"]).content
    text = "".join(p.get_text() for p in pymupdf.open(stream=red, filetype="pdf"))
    for secret in ("jane.example@example.com", "4111 1111 1111 1111", "ABCPE1234F", AADHAAR, "billing@example.org"):
        assert secret not in text
    assert "TAX INVOICE" in text  # non-sensitive content survives
    assert pymupdf.open(stream=red, filetype="pdf").metadata.get("author") in ("", None)

    deps = client.get(f"/api/v1/artifacts/{arts['redacted_document']['id']}/dependencies").json()
    assert [a["artifact_type"] for a in deps["depends_on"]] == ["pii_report"]
    md = client.get(arts["markdown"]["download_url"]).text
    assert "| Item | Qty | Price |" in md


def test_human_review_redacts_only_approved(client, pdf_bytes, drain):
    doc = upload(client, pdf_bytes, template="document_intake").json()
    drain()
    ents = client.get(f"/api/v1/documents/{doc['id']}/model").json()["entities"]
    email = next(e for e in ents if e["type"] == "EMAIL" and e["page_number"] == 1)
    job = client.post("/api/v1/process/redact", json={"document_id": doc["id"],
                                                      "config": {"entity_ids": [email["entity_id"]]}}).json()
    drain()
    res = client.get(f"/api/v1/jobs/{job['id']}/result").json()
    assert res["status"] == "completed" and res["result"]["redacted"] == 1
    red = client.get(res["artifacts"][0]["download_url"]).content
    text = "".join(p.get_text() for p in pymupdf.open(stream=red, filetype="pdf"))
    assert email["text"] not in text and "ABCPE1234F" in text


def test_workflow_crud_validation_and_batch(client, pdf_bytes, drain):
    bad = client.post("/api/v1/workflows", json={"name": "cyc", "definition": {"nodes": [
        {"id": "a", "engine": "ocr", "depends_on": ["b"]}, {"id": "b", "engine": "pii", "depends_on": ["a"]}]}})
    assert bad.status_code == 422 and "cycle" in bad.json()["detail"]
    assert client.post("/api/v1/workflows", json={"name": "x", "definition": {"nodes": [
        {"id": "a", "engine": "teleport"}]}}).status_code == 422

    wf = client.post("/api/v1/workflows", json={"name": "Extract", "definition": {"nodes": [
        {"id": "ocr", "engine": "ocr"}, {"id": "cls", "engine": "classify", "depends_on": ["ocr"]}]}}).json()
    upd = client.put(f"/api/v1/workflows/{wf['id']}", json={**wf, "description": "v2"}).json()
    assert upd["version"] == 2

    other = make_other_pdf()
    ids = [upload(client, pdf_bytes).json()["id"], upload(client, other, name="letter.pdf").json()["id"]]
    execs = client.post(f"/api/v1/workflows/{wf['id']}/execute", json={"document_ids": ids})
    assert execs.status_code == 202 and len(execs.json()) == 2
    drain()
    listed = client.get(f"/api/v1/workflows/{wf['id']}/executions").json()
    assert all(e["status"] == "completed" for e in listed)
    labels = {client.get(f"/api/v1/documents/{i}").json()["doc_type"] for i in ids}
    assert labels == {"invoice", "letter"}
    stats = client.get("/api/v1/stats").json()
    assert stats["documents"] == 2 and stats["processed"] == 2 and stats["running_jobs"] == 0


def test_failed_upstream_and_retry(client, pdf_bytes, drain, monkeypatch):
    doc = upload(client, pdf_bytes).json()
    wf = client.post("/api/v1/workflows", json={"name": "w", "definition": {"nodes": [
        {"id": "ocr", "engine": "ocr"}, {"id": "pii", "engine": "pii", "depends_on": ["ocr"]}]}}).json()
    from prodoc.engines.extraction import engine as ext

    calls = {"n": 0}
    real = ext._extract_native

    def flaky(*a, **k):
        calls["n"] += 1
        raise RuntimeError("worker crashed")

    monkeypatch.setattr(ext, "_extract_native", flaky)
    ex = client.post(f"/api/v1/workflows/{wf['id']}/execute", json={"document_ids": [doc["id"]]}).json()[0]
    drain()
    jobs = {j["node_id"]: j for j in client.get(f"/api/v1/executions/{ex['id']}").json()["jobs"]}
    assert jobs["ocr"]["status"] == "failed" and jobs["ocr"]["attempts"] == 3 and calls["n"] == 3
    assert jobs["pii"]["status"] == "failed" and jobs["pii"]["error"].startswith("Upstream job")
    assert client.get(f"/api/v1/artifacts?document_id={doc['id']}").json() == []

    monkeypatch.setattr(ext, "_extract_native", real)
    assert client.post(f"/api/v1/jobs/{jobs['ocr']['id']}/retry").status_code == 200
    drain()
    assert client.get(f"/api/v1/executions/{ex['id']}").json()["status"] == "completed"


def test_image_coordinates_in_pixels(client, drain):
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (900, 200), "white")
    ImageDraw.Draw(img).text((20, 80), "x", fill="black", font=ImageFont.load_default())
    buf = io.BytesIO()
    img.save(buf, "PNG")
    doc = client.post("/api/v1/documents", files={"file": ("scan.png", buf.getvalue(), "image/png")}).json()
    job = client.post("/api/v1/process/ocr", json={"document_id": doc["id"], "provider": "native"}).json()
    drain()
    res = client.get(f"/api/v1/jobs/{job['id']}").json()
    assert res["status"] == "completed"
    assert res["result"]["pages_needing_ocr"] == [1]
    page = client.get(f"/api/v1/documents/{doc['id']}/model").json()["pages"][0]
    assert page["unit"] == "px" and page["width"] == 900


def test_engines_registry(client):
    engines = {e["engine_id"]: e for e in client.get("/api/v1/engines").json()}
    assert {"ocr", "classify", "pii", "redact"} <= set(engines)
    names = {p["name"] for p in engines["ocr"]["providers"]}
    assert {"auto", "native", "tesseract", "rapidocr", "paddleocr", "google_vision", "anthropic",
            "openai_compatible"} <= names
    assert engines["pii"]["requires"] == ["ocr"]


def make_other_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Dear Hiring Team,", fontsize=11)
    page.insert_text((72, 100), "Thank you for your time. To whom it may concern.", fontsize=11)
    page.insert_text((72, 128), "Sincerely, Sam", fontsize=11)
    return doc.tobytes()


def test_redact_image_removes_pixels():
    from PIL import Image

    from prodoc.engines.pii.redaction import redact_image
    from prodoc.schemas.document_model import Entity

    img = Image.new("RGB", (100, 50), (255, 0, 0))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    e = Entity(entity_id="pii_00000", type="EMAIL", text="a@b.co", page_number=1, block_id="b",
               bbox=(10, 10, 40, 30), boxes=[(10, 10, 40, 30)])
    out = Image.open(io.BytesIO(redact_image(buf.getvalue(), [e], (0, 0, 0))))
    assert out.getpixel((25, 20)) == (0, 0, 0) and out.getpixel((80, 40)) == (255, 0, 0)
