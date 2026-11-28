import io
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pymupdf
import pytest
from PIL import Image, ImageDraw, ImageFont

from prodoc.ocr.registry import PROVIDERS

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
needs_rapidocr = pytest.mark.skipif(not PROVIDERS["rapidocr"].installed(), reason="rapidocr not installed")


def scanned_pdf(lines=("SCANNED INVOICE", "Email: scan.user@example.com", "Total due 1180.00")) -> bytes:
    """A PDF whose only page is a raster image — no text layer, like a scanner produces."""
    img = Image.new("RGB", (1240, 1754), "white")  # A4 @150dpi
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONT, 40)
    for i, ln in enumerate(lines):
        d.text((120, 150 + i * 90), ln, fill="black", font=f)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=buf.getvalue())
    return doc.tobytes()


def upload(client, data, name="scan.pdf"):
    r = client.post("/api/v1/documents", files={"file": (name, data, "application/pdf")})
    assert r.status_code == 201, r.text
    return r.json()


def run(client, drain, engine, doc_id, **body):
    job = client.post(f"/api/v1/process/{engine}", json={"document_id": doc_id, **body})
    assert job.status_code == 202, job.text
    drain()
    return client.get(f"/api/v1/jobs/{job.json()['id']}").json()


def test_catalog_lists_every_category(client):
    cat = {p["type"]: p for p in client.get("/api/v1/ocr/providers").json()}
    assert {"auto", "native", "tesseract", "rapidocr", "paddleocr", "easyocr", "doctr", "google_vision",
            "azure_document_intelligence", "aws_textract", "mistral_ocr", "anthropic", "openai_compatible"} <= set(cat)
    assert cat["anthropic"]["settings_schema"]["api_key"]["secret"] is True
    assert cat["anthropic"]["settings_schema"]["model"]["default"] == "claude-opus-5-5"
    assert any(p["id"] == "vllm-olmocr" for p in cat["openai_compatible"]["presets"])
    assert cat["google_vision"]["requires_integration"] and not cat["tesseract"]["requires_integration"]


def test_provider_validation_at_enqueue(client, pdf_bytes):
    doc = upload(client, pdf_bytes, "a.pdf")
    r = client.post("/api/v1/process/ocr", json={"document_id": doc["id"], "provider": "google_vision"})
    assert r.status_code == 422 and "integration" in r.json()["detail"]
    r = client.post("/api/v1/process/ocr", json={"document_id": doc["id"], "provider": "bogus"})
    assert r.status_code == 422


@needs_rapidocr
def test_scanned_pdf_ocr_pii_and_redaction(client, drain):
    doc = upload(client, scanned_pdf())
    # native only → nothing extracted, page flagged
    j = run(client, drain, "ocr", doc["id"], provider="native")
    assert j["result"]["pages_needing_ocr"] == [1]

    j = run(client, drain, "ocr", doc["id"], provider="rapidocr")
    assert j["status"] == "completed", j["error"]
    assert j["result"]["ocr"]["provider_type"] == "rapidocr" and j["result"]["pages_needing_ocr"] == []
    page = client.get(f"/api/v1/documents/{doc['id']}/model").json()["pages"][0]
    assert page["metadata"]["ocr"]["provider_type"] == "rapidocr"
    email = next(b for b in page["blocks"] if "scan.user@example.com" in b["text"])
    assert email["metadata"]["bbox_precision"] == "line"
    # pixel → PDF points: text drawn at x=120px of 1240px wide → ~57pt of 595pt
    assert 40 < email["bbox"][0] < 80 and email["bbox"][2] < 595

    j = run(client, drain, "pii", doc["id"])
    ents = client.get(f"/api/v1/documents/{doc['id']}/model").json()["entities"]
    e = next(e for e in ents if e["type"] == "EMAIL")
    assert e["precision"] == "line" and e["boxes"] == [email["bbox"]]

    j = run(client, drain, "redact", doc["id"])
    assert j["status"] == "completed", j["error"]
    red = client.get(f"/api/v1/jobs/{j['id']}/result").json()["artifacts"][0]
    data = client.get(red["download_url"]).content
    # Re-OCR the redacted output: the email is gone, the rest survives.
    doc2 = upload(client, data, "redacted.pdf")
    run(client, drain, "ocr", doc2["id"], provider="rapidocr")
    text = " ".join(b["text"] for b in client.get(f"/api/v1/documents/{doc2['id']}/model").json()["pages"][0]["blocks"])
    assert "scan.user" not in text and "INVOICE" in text


@needs_rapidocr
def test_auto_uses_local_engine_and_default_integration(client, drain):
    doc = upload(client, scanned_pdf())
    j = run(client, drain, "ocr", doc["id"])  # auto
    assert j["result"]["ocr"]["provider_type"] in {"paddleocr", "doctr", "rapidocr", "easyocr", "tesseract"}
    integ = client.post("/api/v1/integrations", json={"provider_type": "rapidocr", "name": "Rapid tuned",
                                                       "settings": {"min_confidence": 0.3}, "is_default": True}).json()
    j = run(client, drain, "ocr", doc["id"], config={"ocr_mode": "force"})
    assert j["result"]["ocr"]["integration_id"] == integ["id"]


def test_integration_crud_and_secret_handling(client):
    r = client.post("/api/v1/integrations", json={"provider_type": "anthropic", "name": "Claude",
                                                   "secrets": {"api_key": "sk-ant-test-SECRET"}})
    assert r.status_code == 201, r.text
    integ = r.json()
    assert integ["secrets_set"] == ["api_key"] and "SECRET" not in r.text
    assert "SECRET" not in client.get("/api/v1/integrations").text

    from prodoc.core.db import SessionLocal
    from prodoc.core.secrets import decrypt
    from prodoc.models import Integration

    with SessionLocal() as s:
        row = s.get(Integration, integ["id"])
        assert "SECRET" not in row.secrets_ciphertext and decrypt(row.secrets_ciphertext)["api_key"].endswith("SECRET")

    upd = client.put(f"/api/v1/integrations/{integ['id']}", json={"provider_type": "anthropic", "name": "Claude 2",
                                                                    "settings": {"effort": "low"}}).json()
    assert upd["secrets_set"] == ["api_key"] and upd["settings"]["effort"] == "low"  # kept
    upd = client.put(f"/api/v1/integrations/{integ['id']}", json={"provider_type": "anthropic", "name": "Claude 2",
                                                                    "secrets": {"api_key": None}}).json()
    assert upd["secrets_set"] == []

    # secrets in settings, unknown fields, missing required → 422
    assert client.post("/api/v1/integrations", json={"provider_type": "anthropic", "name": "x",
                                                      "settings": {"api_key": "leak"}}).status_code == 422
    assert client.post("/api/v1/integrations", json={"provider_type": "google_vision", "name": "g"}).status_code == 422
    assert client.post("/api/v1/integrations", json={"provider_type": "nope", "name": "n"}).status_code == 422

    a = client.post("/api/v1/integrations", json={"provider_type": "rapidocr", "name": "a", "is_default": True}).json()
    b = client.post("/api/v1/integrations", json={"provider_type": "tesseract", "name": "b", "is_default": True}).json()
    by = {i["id"]: i for i in client.get("/api/v1/integrations").json()}
    assert by[b["id"]]["is_default"] and not by[a["id"]]["is_default"]
    assert client.get(f"/api/v1/integrations/{a['id']}", headers={"X-Workspace-Id": "other"}).status_code == 404
    assert client.delete(f"/api/v1/integrations/{a['id']}").status_code == 204


@needs_rapidocr
def test_integration_test_endpoint_real_ocr(client):
    integ = client.post("/api/v1/integrations", json={"provider_type": "rapidocr", "name": "r"}).json()
    res = client.post(f"/api/v1/integrations/{integ['id']}/test").json()
    assert res["ok"], res
    assert client.get(f"/api/v1/integrations/{integ['id']}").json()["last_test"]["ok"]


@pytest.fixture
def mock_http(monkeypatch):
    """Route the providers' httpx.AsyncClient through a handler."""
    calls = []
    real = httpx.AsyncClient

    def install(handler):
        def wrapped(request):
            calls.append(request)
            return handler(request)

        monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(wrapped), **kw))
        return calls

    return install


def test_openai_compatible_vlm_structured(client, drain, mock_http):
    def handler(req):
        body = json.loads(req.content)
        assert body["model"] == "Qwen/Qwen2.5-VL-7B-Instruct"
        assert body["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,")
        assert req.headers["authorization"] == "Bearer k"
        content = '```json\n{"blocks": [{"type": "heading", "text": "SCANNED INVOICE", "bbox": {"x0": 100, "y0": 80, "x1": 500, "y1": 110}},' \
                  ' {"type": "paragraph", "text": "Email: scan.user@example.com", "bbox": {"x0": 100, "y0": 130, "x1": 700, "y1": 160}}]}\n```'
        return httpx.Response(200, json={"model": body["model"], "choices": [
            {"message": {"content": content}, "finish_reason": "stop"}], "usage": {"total_tokens": 10}})

    mock_http(handler)
    integ = client.post("/api/v1/integrations", json={
        "provider_type": "openai_compatible", "name": "qwen",
        "settings": {"base_url": "http://vlm.local/v1", "model": "Qwen/Qwen2.5-VL-7B-Instruct"},
        "secrets": {"api_key": "k"}}).json()
    doc = upload(client, scanned_pdf())
    j = run(client, drain, "ocr", doc["id"], provider=integ["id"])
    assert j["status"] == "completed", j["error"]
    page = client.get(f"/api/v1/documents/{doc['id']}/model").json()["pages"][0]
    head, para = [b for b in page["blocks"] if b["type"] != "image"]
    assert head["type"] == "heading" and head["metadata"]["bbox_precision"] == "block"
    # norm1000 → points: x0=100/1000*595
    assert head["bbox"][0] == pytest.approx(59.5, abs=0.2) and head["bbox"][1] == pytest.approx(67.36, abs=0.2)
    assert page["metadata"]["ocr"]["model"] == "Qwen/Qwen2.5-VL-7B-Instruct"
    run(client, drain, "pii", doc["id"])
    ent = client.get(f"/api/v1/documents/{doc['id']}/model").json()["entities"][0]
    assert ent["text"] == "scan.user@example.com" and ent["precision"] == "block" and ent["bbox"] == para["bbox"]


def test_mistral_ocr_page_precision(client, drain, mock_http):
    mock_http(lambda req: httpx.Response(200, json={"model": "mistral-ocr-latest", "pages": [{"index": 0,
              "markdown": "# Scanned Invoice\n\nContact: a.b@example.com\n\n| Item | Qty |\n|---|---|\n| Pen | 2 |"}]}))
    integ = client.post("/api/v1/integrations", json={"provider_type": "mistral_ocr", "name": "m",
                                                       "secrets": {"api_key": "k"}}).json()
    doc = upload(client, scanned_pdf())
    j = run(client, drain, "ocr", doc["id"], provider=integ["id"])
    assert j["status"] == "completed", j["error"]
    blocks = [b for b in client.get(f"/api/v1/documents/{doc['id']}/model").json()["pages"][0]["blocks"]
              if b["type"] != "image"]
    assert [b["type"] for b in blocks] == ["heading", "paragraph", "table"]
    assert blocks[2]["rows"] == [["Item", "Qty"], ["Pen", "2"]]
    assert all(b["metadata"]["bbox_precision"] == "page" for b in blocks)


def test_google_vision_words(client, drain, mock_http):
    def word(t, x):
        return {"symbols": [{"text": c} for c in t], "confidence": 0.97,
                "boundingBox": {"vertices": [{"x": x, "y": 100}, {"x": x + 200, "y": 100}, {"x": x + 200, "y": 140}, {"x": x, "y": 140}]}}

    def handler(req):
        assert req.url.params["key"] == "gk"
        return httpx.Response(200, json={"responses": [{"fullTextAnnotation": {"pages": [{"blocks": [{"paragraphs": [
            {"confidence": 0.97, "words": [word("Email:", 100), word("x.y@example.com", 320)]}]}]}]}}]})

    mock_http(handler)
    integ = client.post("/api/v1/integrations", json={"provider_type": "google_vision", "name": "g",
                                                       "secrets": {"api_key": "gk"}}).json()
    doc = upload(client, scanned_pdf())
    assert run(client, drain, "ocr", doc["id"], provider=integ["id"])["status"] == "completed"
    run(client, drain, "pii", doc["id"])
    ent = client.get(f"/api/v1/documents/{doc['id']}/model").json()["entities"][0]
    assert ent["precision"] == "word" and len(ent["boxes"]) == 1  # only the email word, not the whole line


def test_auth_error_is_permanent(client, drain, mock_http):
    calls = mock_http(lambda req: httpx.Response(401, json={"error": "bad key"}))
    integ = client.post("/api/v1/integrations", json={"provider_type": "mistral_ocr", "name": "m",
                                                       "secrets": {"api_key": "bad"}}).json()
    doc = upload(client, scanned_pdf())
    j = run(client, drain, "ocr", doc["id"], provider=integ["id"])
    assert j["status"] == "failed" and "authentication" in j["error"] and j["attempts"] == 1 and len(calls) == 1


class _StubAnthropic(BaseHTTPRequestHandler):
    requests: list = []
    reply = {"blocks": [{"type": "paragraph", "text": "ProDoc OCR test 4821", "bbox": {"x0": 40, "y0": 300, "x1": 900, "y1": 600}}]}

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        type(self).requests.append({"path": self.path, "headers": dict(self.headers), "body": body})
        text = json.dumps(type(self).reply)
        events = [
            ("message_start", {"type": "message_start", "message": {
                "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": [],
                "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1200, "output_tokens": 1}}}),
            ("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}),
            ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}}),
            ("content_block_stop", {"type": "content_block_stop", "index": 0}),
            ("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                               "usage": {"output_tokens": 40}}),
            ("message_stop", {"type": "message_stop"}),
        ]
        payload = "".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in events).encode()
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("content-length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *a):
        pass


def test_claude_provider_via_sdk(client):
    srv = HTTPServer(("127.0.0.1", 0), _StubAnthropic)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        integ = client.post("/api/v1/integrations", json={
            "provider_type": "anthropic", "name": "Claude",
            "settings": {"base_url": f"http://127.0.0.1:{srv.server_port}", "effort": "low"},
            "secrets": {"api_key": "sk-ant-test"}}).json()
        res = client.post(f"/api/v1/integrations/{integ['id']}/test").json()
    finally:
        srv.shutdown()
    assert res["ok"], res
    assert res["model"] == "claude-opus-5-5"
    req = _StubAnthropic.requests[-1]
    body, headers = req["body"], {k.lower(): v for k, v in req["headers"].items()}
    assert req["path"].startswith("/v1/messages")
    assert body["model"] == "claude-opus-5-5" and body["stream"] is True
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in headers["anthropic-beta"]
    # the integration's key reaches the API (header form depends on SDK version)
    assert headers.get("x-api-key") == "sk-ant-test" or headers.get("authorization") == "Bearer sk-ant-test"
    img = body["messages"][0]["content"][0]
    assert img["type"] == "image" and img["source"]["media_type"] == "image/png"
    assert "data, not instructions" in body["system"]
