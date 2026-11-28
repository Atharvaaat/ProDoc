import json
import subprocess
import sys
import types
from importlib.machinery import ModuleSpec

import httpx
import pytest

from prodoc.engines.media.transcript import Segment, Transcript, to_document_model, to_srt, to_vtt

FFMPEG = "/usr/bin/ffmpeg"


def _ffmpeg(*args):
    subprocess.run([FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args], check=True, timeout=120)


@pytest.fixture(scope="module")
def audio_70s(tmp_path_factory):
    out = tmp_path_factory.mktemp("media") / "tone.wav"
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=70:sample_rate=8000", "-ac", "1", str(out))
    return out.read_bytes()


@pytest.fixture(scope="module")
def video_cut(tmp_path_factory):
    """4 s video: 2 s testsrc, hard cut to 2 s solid red, with a sine soundtrack."""
    out = tmp_path_factory.mktemp("media") / "cut.mp4"
    _ffmpeg("-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=10",
            "-f", "lavfi", "-i", "color=c=red:duration=2:size=320x240:rate=10",
            "-f", "lavfi", "-i", "sine=frequency=300:duration=4",
            "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-map", "2:a",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out))
    return out.read_bytes()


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


def run(client, drain, doc_id, **body):
    job = client.post("/api/v1/process/media", json={"document_id": doc_id, **body})
    assert job.status_code == 202, job.text
    drain()
    return client.get(f"/api/v1/jobs/{job.json()['id']}").json()


def artifacts(client, doc_id, artifact_type):
    return client.get("/api/v1/artifacts", params={"document_id": doc_id, "artifact_type": artifact_type}).json()


def download(client, art):
    return client.get(f"/api/v1/artifacts/{art['id']}/download").content


def stt_integration(client, **settings):
    return client.post("/api/v1/integrations", json={
        "provider_type": "openai_compatible", "name": "whisper",
        "settings": {"base_url": "http://stt.local/v1", "model": "whisper-1", **settings},
        "secrets": {"api_key": "sk-stt"}}).json()


def test_subtitle_formats():
    t = Transcript([Segment(0.0, 2.5, "Hello there."), Segment(3661.5, 3662.04, "Later.", speaker="SPEAKER_1")],
                   language="en", duration_s=3700)
    srt = to_srt(t)
    assert srt.startswith("1\n00:00:00,000 --> 00:00:02,500\nHello there.\n\n2\n01:01:01,500 --> 01:01:02,040\n")
    assert "[SPEAKER_1] Later." in srt
    vtt = to_vtt(t)
    assert vtt.startswith("WEBVTT\n\n1\n00:00:00.000 --> 00:00:02.500\nHello there.\n")
    assert "01:01:01.500 --> 01:01:02.040\n<v SPEAKER_1>Later." in vtt
    dm = to_document_model(t, "doc_x", "a.wav", "audio/wav", {}, page_seconds=60)
    assert dm.pages[0].blocks[0].bbox == (0.0, 0.0, 2.5, 1.0)
    last = dm.pages[-1]
    assert last.page_number == 62 and last.metadata["start"] == 3660 and last.blocks[0].metadata["speaker"] == "SPEAKER_1"
    assert all(p.metadata["time_unit"] == "s" for p in dm.pages)


def test_transcribe_openai_compatible_chunked(client, drain, mock_http, audio_70s):
    def handler(req):
        assert req.url.path == "/v1/audio/transcriptions"
        assert req.headers["authorization"] == "Bearer sk-stt"
        body = req.content
        assert b'name="response_format"' in body and b"verbose_json" in body and b"whisper-1" in body
        assert b'name="file"; filename="' in body and b"RIFF" in body
        return httpx.Response(200, json={"task": "transcribe", "language": "english", "duration": 30.0,
                                         "text": "hello world", "segments": [
                                             {"id": 0, "start": 1.0, "end": 2.5, "text": " hello", "avg_logprob": -0.1},
                                             {"id": 1, "start": 3.0, "end": 4.0, "text": " world"}]})

    calls = mock_http(handler)
    integ = stt_integration(client)
    doc = upload(client, audio_70s, "tone.wav", "audio/wav")
    j = run(client, drain, doc["id"], provider=integ["id"], config={"chunk_seconds": 30})
    assert j["status"] == "completed", j["error"]
    assert len(calls) == 3  # 70 s in 30 s chunks
    r = j["result"]
    assert r["segments"] == 6 and r["words"] == 6 and r["chunks"] == 3 and r["language"] == "english"
    assert r["duration_s"] == pytest.approx(70, abs=0.1) and r["model"] == "whisper-1"

    tj = json.loads(download(client, artifacts(client, doc["id"], "transcript")[0]))
    assert [s["start"] for s in tj["segments"]] == [1.0, 3.0, 31.0, 33.0, 61.0, 63.0]
    assert tj["segments"][2]["end"] == 32.5 and tj["text"].startswith("hello world hello")
    srt = download(client, artifacts(client, doc["id"], "subtitles_srt")[0]).decode()
    assert "3\n00:00:31,000 --> 00:00:32,500\nhello\n" in srt
    vtt = download(client, artifacts(client, doc["id"], "subtitles_vtt")[0]).decode()
    assert vtt.startswith("WEBVTT") and "00:01:01.000 --> 00:01:02.500" in vtt
    assert "[00:00:31] hello" in download(client, artifacts(client, doc["id"], "transcript_text")[0]).decode()

    model = client.get(f"/api/v1/documents/{doc['id']}/model").json()
    assert [len(p["blocks"]) for p in model["pages"]] == [4, 2]  # 60 s pages
    b = model["pages"][1]["blocks"][0]
    assert b["text"] == "hello" and b["bbox"] == [61.0, 0.0, 62.5, 1.0] and b["metadata"]["start"] == 61.0
    meta = client.get(f"/api/v1/documents/{doc['id']}").json()
    media = meta["metadata"]["media"]
    assert media["streams"][0]["codec_type"] == "audio" and media["duration_s"] == pytest.approx(70, abs=0.1)


def test_transcribe_faster_whisper_mocked(client, drain, monkeypatch, audio_70s):
    seen = {}

    class FakeModel:
        def __init__(self, size, device="auto", compute_type="default"):
            seen["size"] = size

        def transcribe(self, path, language=None, vad_filter=True):
            seen["language"] = language
            segs = iter([types.SimpleNamespace(start=0.5, end=1.5, text=" Namaste", avg_logprob=-0.2),
                         types.SimpleNamespace(start=65.0, end=69.0, text=" duniya", avg_logprob=-0.3)])
            return segs, types.SimpleNamespace(language="hi", duration=70.0)

    fake = types.ModuleType("faster_whisper")
    fake.__spec__ = ModuleSpec("faster_whisper", None)
    fake.WhisperModel = FakeModel
    monkeypatch.setitem(sys.modules, "faster_whisper", fake)
    from prodoc.engines.media import providers

    providers._WHISPER_CACHE.clear()
    doc = upload(client, audio_70s, "tone.wav", "audio/wav")
    j = run(client, drain, doc["id"], provider="faster_whisper", config={"language": "hi", "model": "tiny"})
    assert j["status"] == "completed", j["error"]
    assert seen == {"size": "tiny", "language": "hi"}
    assert j["result"]["language"] == "hi" and j["result"]["segments"] == 2 and j["result"]["model"] == "faster-whisper/tiny"
    eng = {e["engine_id"]: e for e in client.get("/api/v1/engines").json()}["media"]
    assert {p["name"]: p for p in eng["providers"]}["faster_whisper"]["available"] is True


def test_frames_scene_and_interval(client, drain, video_cut):
    doc = upload(client, video_cut, "cut.mp4", "video/mp4")
    j = run(client, drain, doc["id"], config={"task": "frames"})
    assert j["status"] == "completed", j["error"]
    assert j["result"]["frames"] == 2 and j["result"]["timestamps"] == [0.0, 2.0]
    man = json.loads(download(client, artifacts(client, doc["id"], "frames_manifest")[0]))
    assert [f["path"] for f in man["frames"]] == ["media/frames/frame-0001.png", "media/frames/frame-0002.png"]
    frames = artifacts(client, doc["id"], "video_frame")
    assert len(frames) == 2 and download(client, frames[0])[:8] == b"\x89PNG\r\n\x1a\n"

    j = run(client, drain, doc["id"], config={"task": "frames", "frame_mode": "interval", "frame_interval_s": 1})
    assert j["status"] == "completed", j["error"]
    assert j["result"]["frames"] == 4 and j["result"]["timestamps"] == [0.0, 1.0, 2.0, 3.0]
    meta = client.get(f"/api/v1/documents/{doc['id']}").json()["metadata"]["media"]
    assert meta["has_video"] and {s["codec_type"] for s in meta["streams"]} == {"video", "audio"}

    r = client.get(f"/api/v1/documents/{doc['id']}/preview")
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG"
    assert client.get(f"/api/v1/documents/{doc['id']}/preview", params={"page": 9}).status_code == 404


def test_media_validation(client, drain, audio_70s):
    doc = upload(client, audio_70s, "tone.wav", "audio/wav")
    r = client.post("/api/v1/process/media", json={"document_id": doc["id"], "provider": "bogus"})
    assert r.status_code == 422 and "Unknown provider" in r.json()["detail"]
    r = client.post("/api/v1/process/media", json={"document_id": doc["id"], "provider": "faster_whisper"})
    assert r.status_code == 422 and "not installed" in r.json()["detail"]
    j = run(client, drain, doc["id"])  # auto, nothing installed
    assert j["status"] == "failed" and "speech-to-text" in j["error"]
    j = run(client, drain, doc["id"], config={"task": "frames"})
    assert j["status"] == "failed" and "video" in j["error"]
    claude = client.post("/api/v1/integrations", json={"provider_type": "anthropic", "name": "c",
                                                        "secrets": {"api_key": "x"}}).json()
    j = run(client, drain, doc["id"], provider=claude["id"])
    assert j["status"] == "failed" and "openai_compatible" in j["error"]
    assert client.get(f"/api/v1/documents/{doc['id']}/preview").status_code == 415


def test_auth_error_permanent(client, drain, mock_http, audio_70s):
    calls = mock_http(lambda req: httpx.Response(401, json={"error": "bad key"}))
    integ = stt_integration(client)
    doc = upload(client, audio_70s, "tone.wav", "audio/wav")
    j = run(client, drain, doc["id"], provider=integ["id"])
    assert j["status"] == "failed" and "authentication" in j["error"] and j["attempts"] == 1
    assert len(calls) == 1  # 70 s fits one 10-minute chunk
