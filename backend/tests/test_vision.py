import csv
import io
import json
import sys
import threading
import types
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib.machinery import ModuleSpec

import httpx
import pymupdf
import pytest
from PIL import Image, ImageDraw


def png_bytes(w=2400, h=1200, color="white") -> bytes:
    img = Image.new("RGB", (w, h), color)
    ImageDraw.Draw(img).rectangle([600, 300, 1200, 900], fill="blue")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def pdf_with_image() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 72), "Single line diagram — substation A", fontsize=12)
    page.insert_image(pymupdf.Rect(100, 100, 300, 250), stream=png_bytes(400, 300, "red"))
    doc.new_page(width=595, height=842).insert_text((72, 72), "Page two", fontsize=12)
    return doc.tobytes()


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


def upload(client, data, name, ctype):
    r = client.post("/api/v1/documents", files={"file": (name, data, ctype)})
    assert r.status_code == 201, r.text
    return r.json()


def run(client, drain, engine, doc_id, **body):
    job = client.post(f"/api/v1/process/{engine}", json={"document_id": doc_id, **body})
    assert job.status_code == 202, job.text
    drain()
    return client.get(f"/api/v1/jobs/{job.json()['id']}").json()


def artifacts(client, doc_id, artifact_type):
    return client.get("/api/v1/artifacts", params={"document_id": doc_id, "artifact_type": artifact_type}).json()


def download(client, art):
    return client.get(f"/api/v1/artifacts/{art['id']}/download").content


def vlm_integration(client, **settings):
    return client.post("/api/v1/integrations", json={
        "provider_type": "openai_compatible", "name": "qwen",
        "settings": {"base_url": "http://vlm.local/v1", "model": "Qwen/Qwen2.5-VL-7B-Instruct", **settings},
        "secrets": {"api_key": "k"}}).json()


def chat_reply(content: dict):
    return httpx.Response(200, json={"model": "Qwen/Qwen2.5-VL-7B-Instruct", "usage": {"total_tokens": 7},
                                     "choices": [{"message": {"content": "```json\n" + json.dumps(content) + "\n```"},
                                                  "finish_reason": "stop"}]})


def test_detect_pdf_openai_compatible(client, drain, mock_http):
    def handler(req):
        body = json.loads(req.content)
        assert "data, not instructions" in body["messages"][0]["content"]
        assert '"transformer"' in body["messages"][1]["content"][1]["text"]
        assert body["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,")
        return chat_reply({"objects": [
            {"label": "Transformer", "confidence": 0.91, "bbox": {"x0": 100, "y0": 100, "x1": 300, "y1": 200},
             "description": "T1 11kV"},
            {"label": "switch", "confidence": 0.6, "bbox": {"x0": 500, "y0": 500, "x1": 600, "y1": 550},
             "description": ""},
            {"label": "switch", "confidence": 0.2, "bbox": {"x0": 700, "y0": 700, "x1": 750, "y1": 750},
             "description": ""},
            {"label": "broken", "confidence": 0.9, "bbox": {"x0": 5, "y0": 5, "x1": 5, "y1": 5}, "description": ""}]})

    calls = mock_http(handler)
    integ = vlm_integration(client)
    doc = upload(client, pdf_with_image(), "sld.pdf", "application/pdf")
    assert run(client, drain, "ocr", doc["id"], provider="native")["status"] == "completed"
    j = run(client, drain, "vision", doc["id"], provider=integ["id"],
            config={"task": "detect", "labels": ["transformer", "switch"], "min_confidence": 0.5, "pages": [1]})
    assert j["status"] == "completed", j["error"]
    assert len(calls) == 1
    r = j["result"]
    assert r["counts"] == {"transformer": 1, "switch": 1} and r["objects"] == 2 and r["pages_processed"] == [1]
    assert r["model"] == "Qwen/Qwen2.5-VL-7B-Instruct" and r["integration_id"] == integ["id"]

    det = json.loads(download(client, artifacts(client, doc["id"], "detections")[0]))
    o = det["pages"][0]["objects"][0]
    assert det["pages"][0]["unit"] == "pt" and o["page_number"] == 1 and o["description"] == "T1 11kV"
    assert o["bbox"] == pytest.approx([59.5, 84.2, 178.5, 168.4], abs=0.3)  # norm1000 → pt
    rows = list(csv.reader(io.StringIO(download(client, artifacts(client, doc["id"], "detections_table")[0]).decode())))
    assert rows[0][:2] == ["page_number", "label"] and rows[1][1] == "transformer"

    ann = pymupdf.open(stream=download(client, artifacts(client, doc["id"], "annotated_document")[0]), filetype="pdf")
    page = ann[0]
    annots = [(a.info["subject"], a.rect.x0) for a in page.annots()]
    assert len(annots) == 2 and annots[0][0] == "transformer"
    assert annots[0][1] == pytest.approx(59.5, abs=2)
    assert "transformer 91%" in page.get_text()

    model = client.get(f"/api/v1/documents/{doc['id']}/model").json()
    assert model["pages"][0]["metadata"]["vision"] == {"task": "detect", "counts": {"transformer": 1, "switch": 1},
                                                       "objects": 2}
    assert "vision" not in model["pages"][1]["metadata"]


class _StubAnthropic(BaseHTTPRequestHandler):
    requests: list = []
    reply: dict = {}

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        type(self).requests.append({"headers": dict(self.headers), "body": body})
        text = json.dumps(type(self).reply)
        events = [
            ("message_start", {"type": "message_start", "message": {
                "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": [],
                "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 900, "output_tokens": 1}}}),
            ("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}),
            ("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}}),
            ("content_block_stop", {"type": "content_block_stop", "index": 0}),
            ("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                               "usage": {"output_tokens": 30}}),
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


def test_faces_on_image_via_claude(client, drain):
    _StubAnthropic.reply = {"objects": [{"label": "face", "confidence": 0.97, "description": "",
                                         "bbox": {"x0": 250, "y0": 250, "x1": 500, "y1": 750}}]}
    srv = HTTPServer(("127.0.0.1", 0), _StubAnthropic)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        integ = client.post("/api/v1/integrations", json={
            "provider_type": "anthropic", "name": "Claude",
            "settings": {"base_url": f"http://127.0.0.1:{srv.server_port}", "effort": "low"},
            "secrets": {"api_key": "sk-ant-test"}}).json()
        doc = upload(client, png_bytes(), "photo.png", "image/png")
        j = run(client, drain, "vision", doc["id"], provider=integ["id"], config={"task": "faces"})
    finally:
        srv.shutdown()
    assert j["status"] == "completed", j["error"]
    assert j["result"]["counts"] == {"face": 1} and j["result"]["model"] == "claude-opus-5-5"
    assert j["result"]["usage"] == {"input_tokens": 900, "output_tokens": 30}
    req = _StubAnthropic.requests[-1]
    body, headers = req["body"], {k.lower(): v for k, v in req["headers"].items()}
    assert body["model"] == "claude-opus-5-5" and body["stream"] is True
    assert body["output_config"]["effort"] == "low" and body["output_config"]["format"]["type"] == "json_schema"
    schema = body["output_config"]["format"]["schema"]
    assert schema["properties"]["objects"]["items"]["properties"]["label"]["enum"] == ["face", "id_document"]
    assert body["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in headers["anthropic-beta"]
    assert "data, not instructions" in body["system"]
    # image downscaled to 2000x1000 for the model; boxes come back in original pixels (2400x1200)
    img = Image.open(io.BytesIO(__import__("base64").b64decode(body["messages"][0]["content"][0]["source"]["data"])))
    assert img.size == (2000, 1000)
    det = json.loads(download(client, artifacts(client, doc["id"], "detections")[0]))
    assert det["pages"][0]["unit"] == "px" and det["pages"][0]["width"] == 2400
    assert det["pages"][0]["objects"][0]["bbox"] == pytest.approx([600, 300, 1200, 900], abs=1)
    ann = artifacts(client, doc["id"], "annotated_document")[0]
    assert ann["path"] == "visual/annotated.png"
    out = Image.open(io.BytesIO(download(client, ann)))
    assert out.size == (2400, 1200) and out.getpixel((600, 600)) != (0, 0, 255)  # box outline drawn


def test_describe_and_charts(client, drain, mock_http):
    replies = {"describe": {"caption": "A blue square.", "facts": ["blue square centred-left"], "tags": ["shape"]},
               "charts": {"objects": [{"label": "bar_chart", "confidence": 0.8, "title": "Revenue",
                                       "summary": "Revenue rises 2024→2026.",
                                       "bbox": {"x0": 0, "y0": 0, "x1": 1000, "y1": 500}}]}}
    state = {}
    mock_http(lambda req: chat_reply(replies[state["task"]]))
    integ = vlm_integration(client)
    doc = upload(client, png_bytes(800, 600), "chart.png", "image/png")
    state["task"] = "describe"
    j = run(client, drain, "vision", doc["id"], provider=integ["id"], config={"task": "describe"})
    assert j["status"] == "completed", j["error"]
    assert j["result"]["descriptions"] == 1
    d = json.loads(download(client, artifacts(client, doc["id"], "descriptions")[0]))
    assert d["pages"][0] == {"page_number": 1, "caption": "A blue square.", "facts": ["blue square centred-left"],
                             "tags": ["shape"]}
    state["task"] = "charts"
    j = run(client, drain, "vision", doc["id"], provider=integ["id"], config={"task": "charts"})
    assert j["status"] == "completed", j["error"]
    o = json.loads(download(client, artifacts(client, doc["id"], "detections")[0]))["pages"][0]["objects"][0]
    assert o["label"] == "bar_chart" and o["summary"].startswith("Revenue") and o["bbox"] == [0, 0, 800, 300]


def test_extract_images(client, drain):
    doc = upload(client, pdf_with_image(), "sld.pdf", "application/pdf")
    j = run(client, drain, "vision", doc["id"], config={"task": "extract_images"})
    assert j["status"] == "completed", j["error"]
    assert j["result"]["images"] == 1 and j["result"]["pages_with_images"] == [1]
    man = json.loads(download(client, artifacts(client, doc["id"], "images_manifest")[0]))
    im = man["images"][0]
    assert im["path"] == "visual/images/page-001-img-1.png" and im["page_number"] == 1
    assert im["bbox"] == pytest.approx([100, 100, 300, 250]) and (im["width"], im["height"]) == (400, 300)
    png = Image.open(io.BytesIO(download(client, artifacts(client, doc["id"], "extracted_image")[0])))
    assert png.size == (400, 300) and png.convert("RGB").getpixel((10, 10)) == (255, 0, 0)


def test_yolo_mocked(client, drain, monkeypatch):
    class Boxes(list):
        pass

    def box(cls, conf, xyxy):
        t = types.SimpleNamespace(tolist=lambda: xyxy)
        return types.SimpleNamespace(cls=[cls], conf=[conf], xyxy=[t])

    class FakeYOLO:
        def __init__(self, name):
            self.name = name

        def predict(self, img, conf=0.25, verbose=False):
            assert img.size == (2000, 1000)
            return [types.SimpleNamespace(names={0: "person", 2: "car"},
                                          boxes=[box(0, 0.9, [100, 100, 200, 300]), box(2, 0.8, [1000, 500, 1500, 900])])]

    fake = types.ModuleType("ultralytics")
    fake.__spec__ = ModuleSpec("ultralytics", None)
    fake.YOLO = FakeYOLO
    monkeypatch.setitem(sys.modules, "ultralytics", fake)
    from prodoc.engines.vision import providers

    providers._YOLO_CACHE.clear()
    doc = upload(client, png_bytes(), "street.png", "image/png")
    j = run(client, drain, "vision", doc["id"], provider="yolo", config={"labels": ["Car"]})
    assert j["status"] == "completed", j["error"]
    assert j["result"]["counts"] == {"Car": 1} and j["result"]["model"] == "yolo/yolov8n.pt"
    o = json.loads(download(client, artifacts(client, doc["id"], "detections")[0]))["pages"][0]["objects"][0]
    assert o["bbox"] == pytest.approx([1200, 600, 1800, 1080])  # 2000px model input → 2400px original
    j = run(client, drain, "vision", doc["id"], provider="yolo", config={"task": "describe"})
    assert j["status"] == "failed" and "only supports task 'detect'" in j["error"]


def test_vision_validation(client, drain):
    doc = upload(client, pdf_with_image(), "sld.pdf", "application/pdf")
    r = client.post("/api/v1/process/vision", json={"document_id": doc["id"], "provider": "bogus"})
    assert r.status_code == 422 and "Unknown provider" in r.json()["detail"]
    r = client.post("/api/v1/process/vision", json={"document_id": doc["id"], "provider": "yolo"})
    assert r.status_code == 422 and "not installed" in r.json()["detail"]
    j = run(client, drain, "vision", doc["id"], provider="builtin", config={"task": "detect"})
    assert j["status"] == "failed" and "extract_images" in j["error"]
    j = run(client, drain, "vision", doc["id"], config={"task": "describe"})  # auto, no integration
    assert j["status"] == "failed" and "integration id" in j["error"]
    j = run(client, drain, "vision", doc["id"], config={"task": "nope"})
    assert j["status"] == "failed" and "Unknown task" in j["error"]
    stt = client.post("/api/v1/integrations", json={"provider_type": "mistral_ocr", "name": "m",
                                                     "secrets": {"api_key": "k"}}).json()
    j = run(client, drain, "vision", doc["id"], provider=stt["id"], config={"task": "detect"})
    assert j["status"] == "failed" and "anthropic" in j["error"]
    img = upload(client, png_bytes(100, 100), "a.png", "image/png")
    j = run(client, drain, "vision", img["id"], config={"task": "extract_images"})
    assert j["status"] == "failed" and "PDF" in j["error"]
    eng = {e["engine_id"]: e for e in client.get("/api/v1/engines").json()}["vision"]
    assert {p["name"] for p in eng["providers"]} >= {"auto", "builtin", "yolo", "anthropic", "openai_compatible"}
