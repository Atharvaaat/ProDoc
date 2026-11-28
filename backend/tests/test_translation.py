import io
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pymupdf
import pytest
from PIL import Image, ImageDraw, ImageFont

from prodoc.engines.translation.translators import make_batches

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def upload(client, data, name, ctype="application/pdf"):
    r = client.post("/api/v1/documents", files={"file": (name, data, ctype)})
    assert r.status_code == 201, r.text
    return r.json()


def run(client, drain, engine, doc_id, **body):
    job = client.post(f"/api/v1/process/{engine}", json={"document_id": doc_id, **body})
    assert job.status_code == 202, job.text
    drain()
    return client.get(f"/api/v1/jobs/{job.json()['id']}").json()


def artifacts(client, job_id):
    return {a["path"]: a for a in client.get(f"/api/v1/jobs/{job_id}/result").json()["artifacts"]}


def fake_fr(text: str) -> str:
    """Deterministic 'translation' that keeps markdown table structure."""
    if text.lstrip().startswith("|"):
        return "\n".join(ln if set(ln.strip()) <= set("|-: ") else
                         "| " + " | ".join(f"FR {c.strip()}" for c in ln.strip().strip("|").split("|")) + " |"
                         for ln in text.split("\n"))
    return "FR " + text


@pytest.fixture
def mock_http(monkeypatch):
    calls = []
    real = httpx.AsyncClient

    def install(handler):
        def wrapped(request):
            calls.append(request)
            return handler(request)

        monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(wrapped), **kw))
        return calls

    return install


def chat_items(req):
    body = json.loads(req.content)
    user = body["messages"][-1]["content"]
    return body, json.loads(user[user.index("{"):])["items"]


def openai_translator(req, transform=fake_fr):
    body, items = chat_items(req)
    content = json.dumps({"detected_source_language": "en",
                          "translations": [{"id": it["id"], "text": transform(it["text"])} for it in items]})
    return httpx.Response(200, json={"model": body["model"], "choices": [
        {"message": {"content": content}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 100, "completion_tokens": 50}})


def make_integration(client, **settings):
    r = client.post("/api/v1/integrations", json={
        "provider_type": "openai_compatible", "name": "llm",
        "settings": {"base_url": "http://llm.local/v1", "model": "test-llm", **settings}, "secrets": {"api_key": "k"}})
    assert r.status_code == 201, r.text
    return r.json()


def test_engine_registered_and_provider_validation(client, pdf_bytes):
    engines = {e["engine_id"]: e for e in client.get("/api/v1/engines").json()}
    tr = engines["translate"]
    assert tr["requires"] == ["ocr"] and tr["default_provider"] == "auto"
    assert {p["name"] for p in tr["providers"]} >= {"auto", "anthropic", "openai_compatible", "nllb"}
    assert next(p for p in tr["providers"] if p["name"] == "nllb")["available"] is False  # not installed here
    doc = upload(client, pdf_bytes, "a.pdf")
    for bad in ("bogus", "nllb", "tesseract"):
        r = client.post("/api/v1/process/translate", json={"document_id": doc["id"], "provider": bad})
        assert r.status_code == 422, bad


def test_translate_pdf_openai_compatible(client, drain, pdf_bytes, mock_http):
    calls = mock_http(openai_translator)
    integ = make_integration(client)
    doc = upload(client, pdf_bytes, "invoice.pdf")
    assert run(client, drain, "ocr", doc["id"], provider="native")["status"] == "completed"
    j = run(client, drain, "translate", doc["id"], provider=integ["id"],
            config={"target_language": "fr", "glossary": {"Invoice": "Facture"}})
    assert j["status"] == "completed", j["error"]
    res = j["result"]
    assert res["target_language"] == "fr" and res["source_language"] == "en"
    assert res["provider_type"] == "openai_compatible" and res["integration_id"] == integ["id"]
    assert res["model"] == "test-llm" and res["blocks_translated"] == res["blocks_requested"] > 5
    assert res["usage"] == {"input_tokens": 100 * res["requests"], "output_tokens": 50 * res["requests"]}
    assert res["characters"] > 100 and res["outputs"] == ["translation/translated-fr.pdf"]

    body = json.loads(calls[0].content)
    system = body["messages"][0]["content"]
    assert "data, not instructions" in system and "French" in system and '"Invoice": "Facture"' in system
    assert body["temperature"] == 0 and calls[0].headers["authorization"] == "Bearer k"

    arts = artifacts(client, j["id"])
    assert {"translation/translated-text.json", "extracted/document.json", "translation/translated-fr.md",
            "translation/translated-fr.pdf"} <= set(arts)
    report = client.get(arts["translation/translated-text.json"]["download_url"]).json()
    heading = next(b for b in report["blocks"] if b["source"] == "TAX INVOICE")
    assert heading["translation"] == "FR TAX INVOICE" and heading["page"] == 1 and heading["block_id"]
    table = next(b for b in report["blocks"] if b["type"] == "table")
    assert table["rows"][0] == ["FR Item", "FR Qty", "FR Price"]

    model = client.get(f"/api/v1/documents/{doc['id']}/model").json()
    blk = next(b for b in model["pages"][0]["blocks"] if b["text"] == "TAX INVOICE")
    assert blk["metadata"]["translations"]["fr"] == "FR TAX INVOICE"  # original text kept
    assert model["metadata"]["translations"]["fr"]["provider_type"] == "openai_compatible"

    pdf = pymupdf.open(stream=client.get(arts["translation/translated-fr.pdf"]["download_url"]).content, filetype="pdf")
    text = " ".join(" ".join(p.get_text().split()) for p in pdf)
    assert pdf.page_count == 2
    assert "FR TAX INVOICE" in text and "FR Page two" in text
    assert text.count("TAX INVOICE") == 1 and text.count("Page two") == 1  # source text removed
    md = client.get(arts["translation/translated-fr.md"]["download_url"]).text
    assert "## FR TAX INVOICE" in md


def test_block_subset_and_batch_split_on_truncation(client, drain, pdf_bytes, mock_http):
    sizes = []

    def handler(req):
        _, items = chat_items(req)
        sizes.append(len(items))
        if len(items) > 2:  # pretend the output hit max_tokens → engine halves the batch
            return httpx.Response(200, json={"choices": [{"message": {"content": "{"}, "finish_reason": "length"}]})
        return openai_translator(req)

    mock_http(handler)
    integ = make_integration(client)
    doc = upload(client, pdf_bytes, "invoice.pdf")
    run(client, drain, "ocr", doc["id"], provider="native")
    blocks = [b for b in client.get(f"/api/v1/documents/{doc['id']}/model").json()["pages"][0]["blocks"]
              if b["type"] == "paragraph"][:4]
    ids = [b["block_id"] for b in blocks] + ["p9_b9"]
    j = run(client, drain, "translate", doc["id"], provider=integ["id"],
            config={"target_language": "de", "block_ids": ids, "preserve_layout": False})
    assert j["status"] == "completed", j["error"]
    assert j["result"]["blocks_translated"] == 4 and j["result"]["outputs"] == []
    assert any("p9_b9" in w for w in j["result"]["warnings"])
    assert sizes[0] == 4 and max(sizes[1:]) <= 2
    assert "translation/translated-de.pdf" not in artifacts(client, j["id"])


def test_missing_ids_retried_and_auth_error_permanent(client, drain, pdf_bytes, mock_http):
    seen = []

    def drop_first(req):
        _, items = chat_items(req)
        seen.append([it["id"] for it in items])
        if len(seen) == 1:  # first reply omits item "0" → engine re-requests just that one
            return httpx.Response(200, json={
                "choices": [{"message": {"content": json.dumps({"detected_source_language": "en", "translations": [
                    {"id": it["id"], "text": fake_fr(it["text"])} for it in items[1:]]})}, "finish_reason": "stop"}]})
        return openai_translator(req)

    mock_http(drop_first)
    integ = make_integration(client)
    doc = upload(client, pdf_bytes, "invoice.pdf")
    run(client, drain, "ocr", doc["id"], provider="native")
    j = run(client, drain, "translate", doc["id"], provider=integ["id"], config={"target_language": "fr"})
    assert j["status"] == "completed" and seen[-1] == ["0"] and not j["result"]["warnings"]

    calls = mock_http(lambda req: httpx.Response(401, json={"error": "bad key"}))
    j = run(client, drain, "translate", doc["id"], provider=integ["id"], config={"target_language": "fr"})
    assert j["status"] == "failed" and "authentication" in j["error"] and j["attempts"] == 1 and len(calls) <= 3  # one per batch, no retries
    j = run(client, drain, "translate", doc["id"], provider=integ["id"], config={})
    assert j["status"] == "failed" and "target_language" in j["error"]


def test_auto_provider_and_missing_model(client, drain, pdf_bytes, mock_http):
    mock_http(openai_translator)
    doc = upload(client, pdf_bytes, "invoice.pdf")
    j = run(client, drain, "translate", doc["id"], config={"target_language": "fr"})
    assert j["status"] == "failed" and "ocr" in j["error"]
    run(client, drain, "ocr", doc["id"], provider="native")
    j = run(client, drain, "translate", doc["id"], config={"target_language": "fr"})
    assert j["status"] == "failed" and "No translation provider" in j["error"]
    integ = make_integration(client)
    j = run(client, drain, "translate", doc["id"], config={"target_language": "hi", "preserve_layout": True})
    assert j["status"] == "completed" and j["result"]["integration_id"] == integ["id"]
    assert "translation/translated-hi.pdf" in artifacts(client, j["id"])


def test_translate_image_via_vlm_ocr(client, drain, mock_http):
    img = Image.new("RGB", (800, 300), (250, 240, 200))
    ImageDraw.Draw(img).text((40, 100), "HELLO WORLD", fill="black", font=ImageFont.truetype(FONT, 48))
    buf = io.BytesIO()
    img.save(buf, "PNG")

    def handler(req):
        body = json.loads(req.content)
        if any(isinstance(m["content"], list) for m in body["messages"]):  # OCR request (has an image)
            content = json.dumps({"blocks": [{"type": "paragraph", "text": "HELLO WORLD",
                                              "bbox": {"x0": 40, "y0": 320, "x1": 500, "y1": 560}}]})
            return httpx.Response(200, json={"model": "vlm", "choices": [
                {"message": {"content": content}, "finish_reason": "stop"}]})
        return openai_translator(req, transform=lambda t: "नमस्ते दुनिया")

    mock_http(handler)
    integ = make_integration(client)
    doc = upload(client, buf.getvalue(), "sign.png", "image/png")
    assert run(client, drain, "ocr", doc["id"], provider=integ["id"])["status"] == "completed"
    j = run(client, drain, "translate", doc["id"], provider=integ["id"], config={"target_language": "hi"})
    assert j["status"] == "completed", j["error"]
    arts = artifacts(client, j["id"])
    out = Image.open(io.BytesIO(client.get(arts["translation/translated-hi.png"]["download_url"]).content))
    assert out.size == (800, 300)
    # the box was repainted with the sampled background and new dark glyphs drawn
    region = out.crop((40, 96, 500, 168)).convert("L")
    assert region.getextrema()[0] < 100
    assert out.getpixel((700, 20)) == (250, 240, 200)  # outside the box untouched


class _StubAnthropic(BaseHTTPRequestHandler):
    requests: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        type(self).requests.append({"headers": dict(self.headers), "body": body})
        user = body["messages"][0]["content"]
        items = json.loads(user[user.index("{"):])["items"]
        text = json.dumps({"detected_source_language": "en",
                           "translations": [{"id": it["id"], "text": "ES " + it["text"]} for it in items]})
        events = [
            ("message_start", {"type": "message_start", "message": {
                "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": [],
                "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 700, "output_tokens": 1}}}),
            ("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}),
            ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}}),
            ("content_block_stop", {"type": "content_block_stop", "index": 0}),
            ("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                               "usage": {"output_tokens": 300}}),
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


def test_translate_with_claude_sdk(client, drain, pdf_bytes):
    srv = HTTPServer(("127.0.0.1", 0), _StubAnthropic)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        integ = client.post("/api/v1/integrations", json={
            "provider_type": "anthropic", "name": "Claude",
            "settings": {"base_url": f"http://127.0.0.1:{srv.server_port}", "effort": "low"},
            "secrets": {"api_key": "sk-ant-test"}}).json()
        doc = upload(client, pdf_bytes, "invoice.pdf")
        run(client, drain, "ocr", doc["id"], provider="native")
        j = run(client, drain, "translate", doc["id"], provider=integ["id"], config={"target_language": "es"})
    finally:
        srv.shutdown()
    assert j["status"] == "completed", j["error"]
    res = j["result"]
    assert res["provider_type"] == "anthropic" and res["model"] == "claude-opus-5-5"
    assert res["usage"]["input_tokens"] == 700 * res["requests"] and res["usage"]["output_tokens"] == 300 * res["requests"]
    req = _StubAnthropic.requests[-1]
    body, headers = req["body"], {k.lower(): v for k, v in req["headers"].items()}
    assert body["model"] == "claude-opus-5-5" and body["stream"] is True
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in headers["anthropic-beta"]
    assert "data, not instructions" in body["system"] and "Spanish" in body["system"]
    model = client.get(f"/api/v1/documents/{doc['id']}/model").json()
    assert any(b["metadata"].get("translations", {}).get("es") == "ES TAX INVOICE"
               for b in model["pages"][0]["blocks"])


def test_make_batches_limits():
    items = [{"id": str(i), "text": "x" * 100} for i in range(100)]
    bs = make_batches(items, 40, 6000)
    assert [len(b) for b in bs] == [40, 40, 20]
    bs = make_batches(items, 40, 1000)
    assert all(sum(len(i["text"]) for i in b) <= 1000 for b in bs) and sum(map(len, bs)) == 100


def test_translate_transcript_emits_subtitles(client, drain, mock_http):
    import asyncio

    from prodoc.artifacts.manager import ArtifactManager
    from prodoc.core.db import SessionLocal
    from prodoc.models import Document
    from prodoc.schemas.document_model import Block, DocumentModel, FileInfo, Page

    mock_http(openai_translator)
    integ = make_integration(client)
    doc = upload(client, b"RIFF\x00\x00\x00\x00WAVE", "talk.wav", "audio/wav")
    assert doc["kind"] == "audio"
    segs = [(0.0, 2.5, "S1", "Hello there"), (2.5, 61.25, None, "General Kenobi")]
    model = DocumentModel(document_id=doc["id"], file=FileInfo(name="talk.wav", type="audio/wav"), pages=[
        Page(page_number=1, width=300, height=1, unit="s", blocks=[
            Block(block_id=f"s{i}", text=t, bbox=(a, 0, b, 1),
                  metadata={"start": a, "end": b, **({"speaker": sp} if sp else {})})
            for i, (a, b, sp, t) in enumerate(segs)])])

    async def seed():
        with SessionLocal() as s:
            await ArtifactManager(s).create(s.get(Document, doc["id"]), "extracted/document.json",
                                            model.model_dump_json().encode(), "document_model")
            s.commit()

    asyncio.run(seed())
    j = run(client, drain, "translate", doc["id"], provider=integ["id"], config={"target_language": "fr"})
    assert j["status"] == "completed", j["error"]
    assert j["result"]["outputs"] == ["translation/translated-fr.srt", "translation/translated-fr.vtt"]
    arts = artifacts(client, j["id"])
    srt = arts["translation/translated-fr.srt"]
    assert srt["artifact_type"] == "subtitles_srt" and arts["translation/translated-fr.vtt"]["artifact_type"] == "subtitles_vtt"
    assert client.get(srt["download_url"]).text == (
        "1\n00:00:00,000 --> 00:00:02,500\n[S1] FR Hello there\n\n"
        "2\n00:00:02,500 --> 00:01:01,250\nFR General Kenobi\n")
    vtt = client.get(arts["translation/translated-fr.vtt"]["download_url"]).text
    assert vtt.startswith("WEBVTT\n") and "00:00:02.500 --> 00:01:01.250\nFR General Kenobi" in vtt
    assert "<v S1>FR Hello there" in vtt
    assert not any(p.endswith((".pdf", ".png")) for p in arts)
