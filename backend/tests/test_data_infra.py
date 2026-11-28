"""Data infrastructure: collections, connections (local / HTTP / S3), URL import, API keys,
artifact search, storage usage and module summaries."""

import io
import os
import sys
import types
from datetime import datetime, timezone

import httpx
import pytest

OTHER = {"X-Workspace-Id": "other"}


def settings_env(monkeypatch, **env):
    from prodoc.core import config

    for k, v in env.items():
        monkeypatch.setenv(k, v)
    config.get_settings.cache_clear()


def upload(client, data, name="a.pdf", headers=None, **form):
    return client.post("/api/v1/documents", files={"file": (name, data, "application/pdf")}, data=form,
                       headers=headers or {})


# ---------------------------------------------------------------- collections

def test_collections_crud_filter_and_isolation(client):
    c = client.post("/api/v1/collections", json={"name": "Invoices", "description": "Q4", "color": "#ff0000"})
    assert c.status_code == 201, c.text
    col = c.json()
    assert col["id"].startswith("col_") and col["document_count"] == 0 and col["color"] == "#ff0000"

    d1 = upload(client, b"%PDF-1 one", "one.pdf").json()
    d2 = upload(client, b"%PDF-1 two", "two.pdf", collection_id=col["id"]).json()
    d3 = upload(client, b"%PDF-1 three", "three.pdf").json()
    assert upload(client, b"%PDF-1 x", "x.pdf", collection_id="col_nope").status_code == 404

    r = client.post(f"/api/v1/collections/{col['id']}/documents", json={"document_ids": [d1["id"], d2["id"]]})
    assert r.json() == {"added": 1, "already_present": 1, "document_count": 2}
    listed = client.get("/api/v1/collections").json()
    assert [(x["name"], x["document_count"]) for x in listed] == [("Invoices", 2)]
    assert client.get(f"/api/v1/collections?document_id={d3['id']}").json() == []
    assert len(client.get(f"/api/v1/collections?document_id={d1['id']}").json()) == 1

    docs = client.get(f"/api/v1/documents?collection_id={col['id']}").json()
    assert docs["total"] == 2 and {d["id"] for d in docs["items"]} == {d1["id"], d2["id"]}
    assert client.get("/api/v1/documents").json()["total"] == 3
    assert client.get(f"/api/v1/collections/{col['id']}/documents").json()["total"] == 2

    # duplicate upload into the collection adds the existing doc
    dup = upload(client, b"%PDF-1 three", "again.pdf", collection_id=col["id"])
    assert dup.status_code == 200 and dup.json()["duplicate"]
    assert client.get(f"/api/v1/collections/{col['id']}").json()["document_count"] == 3

    upd = client.put(f"/api/v1/collections/{col['id']}", json={"name": "Bills"}).json()
    assert upd["name"] == "Bills" and upd["document_count"] == 3 and upd["color"] is None

    assert client.delete(f"/api/v1/collections/{col['id']}/documents/{d3['id']}").status_code == 204
    assert client.delete(f"/api/v1/collections/{col['id']}/documents/{d3['id']}").status_code == 404
    assert client.delete(f"/api/v1/documents/{d1['id']}").status_code == 204  # membership cascades
    assert client.get(f"/api/v1/collections/{col['id']}").json()["document_count"] == 1

    # tenant isolation
    assert client.get(f"/api/v1/collections/{col['id']}", headers=OTHER).status_code == 404
    assert client.get("/api/v1/collections", headers=OTHER).json() == []
    assert client.get(f"/api/v1/documents?collection_id={col['id']}", headers=OTHER).status_code == 404
    oc = client.post("/api/v1/collections", json={"name": "Mine"}, headers=OTHER).json()
    r = client.post(f"/api/v1/collections/{oc['id']}/documents", json={"document_ids": [d2["id"]]}, headers=OTHER)
    assert r.status_code == 404
    assert client.delete(f"/api/v1/collections/{col['id']}", headers=OTHER).status_code == 404

    assert client.delete(f"/api/v1/collections/{col['id']}").status_code == 204
    assert client.get(f"/api/v1/documents/{d2['id']}").status_code == 200  # documents survive


# ---------------------------------------------------------------- connections: CRUD & secrets

def test_connection_crud_masks_secrets(client):
    from prodoc.core.db import SessionLocal
    from prodoc.models import DataConnection

    providers = {p["type"]: p for p in client.get("/api/v1/connections/providers").json()}
    assert {"s3", "minio", "r2", "b2", "local", "sftp", "http"} <= set(providers)
    assert providers["minio"]["settings_schema"]["secret_access_key"]["secret"] is True
    assert providers["minio"]["connection_type"] == "object_storage"
    assert providers["sftp"]["installed"] is False and providers["http"]["can_browse"] is False

    body = {"name": "Prod MinIO", "provider": "minio",
            "settings": {"endpoint_url": "https://minio.example.com", "bucket": "docs", "prefix": "in/"},
            "secrets": {"access_key_id": "AKIAEXAMPLE", "secret_access_key": "SuperSecret123"}}
    r = client.post("/api/v1/connections", json=body)
    assert r.status_code == 201, r.text
    conn = r.json()
    assert conn["id"].startswith("conn_") and conn["connection_type"] == "object_storage"
    assert conn["secrets_set"] == ["access_key_id", "secret_access_key"] and conn["status"] == "untested"
    for resp in (r, client.get(f"/api/v1/connections/{conn['id']}"), client.get("/api/v1/connections")):
        assert "SuperSecret123" not in resp.text and "AKIAEXAMPLE" not in resp.text
    with SessionLocal() as s:
        row = s.get(DataConnection, conn["id"])
        assert "SuperSecret123" not in (row.secrets_ciphertext or "") and "SuperSecret123" not in str(row.settings)

    # PUT without secrets keeps them; null removes one
    upd = client.put(f"/api/v1/connections/{conn['id']}", json={**body, "name": "Renamed", "secrets": None}).json()
    assert upd["name"] == "Renamed" and upd["secrets_set"] == ["access_key_id", "secret_access_key"]
    upd = client.put(f"/api/v1/connections/{conn['id']}",
                     json={**body, "secrets": {"access_key_id": None}}).json()
    assert upd["secrets_set"] == ["secret_access_key"]

    bad = [{**body, "settings": {**body["settings"], "secret_access_key": "x"}},  # secret in settings
           {**body, "settings": {**body["settings"], "nope": 1}},
           {**body, "settings": {"bucket": "docs"}},  # minio endpoint required
           {**body, "provider": "ftp"},
           {**body, "connection_type": "filesystem"},
           {**body, "secrets": {"password": "x"}}]
    for b in bad:
        assert client.post("/api/v1/connections", json=b).status_code == 422, b

    assert client.get(f"/api/v1/connections/{conn['id']}", headers=OTHER).status_code == 404
    assert client.post(f"/api/v1/connections/{conn['id']}/test", headers=OTHER).status_code == 404
    assert client.get("/api/v1/connections", headers=OTHER).json() == []
    assert client.delete(f"/api/v1/connections/{conn['id']}").status_code == 204
    assert client.get(f"/api/v1/connections/{conn['id']}").status_code == 404


# ---------------------------------------------------------------- local filesystem connector

@pytest.fixture
def local_root(tmp_path, monkeypatch):
    allowed = tmp_path / "allowed"
    root = allowed / "share"
    (root / "sub").mkdir(parents=True)
    (root / "a.pdf").write_bytes(b"%PDF-1 alpha")
    (root / "sub" / "b.pdf").write_bytes(b"%PDF-1 beta")
    (root / "sub" / "copy-of-a.pdf").write_bytes(b"%PDF-1 alpha")
    (root / "notes.exe").write_bytes(b"MZ")
    (root / "empty.txt").write_bytes(b"")
    (tmp_path / "outside.pdf").write_bytes(b"%PDF-1 secret outside")
    os.symlink(tmp_path / "outside.pdf", root / "link.pdf")
    settings_env(monkeypatch, PRODOC_LOCAL_CONNECTION_ROOTS=f"{tmp_path / 'nothing'},{allowed}")
    return root


def test_local_connection_allow_list(client, tmp_path, monkeypatch):
    body = {"name": "Share", "provider": "local", "settings": {"root": str(tmp_path)}}
    settings_env(monkeypatch, PRODOC_LOCAL_CONNECTION_ROOTS="")
    r = client.post("/api/v1/connections", json=body)
    assert r.status_code == 422 and "disabled" in r.json()["detail"]
    (tmp_path / "ok").mkdir()
    settings_env(monkeypatch, PRODOC_LOCAL_CONNECTION_ROOTS=str(tmp_path / "ok"))
    assert client.post("/api/v1/connections", json=body).status_code == 403
    assert client.post("/api/v1/connections", json={**body, "settings": {
        "root": str(tmp_path / "ok" / ".." / "..")}}).status_code == 403
    assert client.post("/api/v1/connections", json={**body, "settings": {"root": "relative"}}).status_code == 422
    good = client.post("/api/v1/connections", json={**body, "settings": {"root": str(tmp_path / "ok")}})
    assert good.status_code == 201
    # allow-list tightened later → the stored connection stops working
    settings_env(monkeypatch, PRODOC_LOCAL_CONNECTION_ROOTS="")
    cid = good.json()["id"]
    assert client.get(f"/api/v1/connections/{cid}/browse").status_code == 422
    t = client.post(f"/api/v1/connections/{cid}/test").json()
    assert t["ok"] is False and "disabled" in t["message"]


def test_local_browse_import_dedup_and_traversal(client, local_root):
    conn = client.post("/api/v1/connections", json={"name": "Share", "provider": "local",
                                                    "settings": {"root": str(local_root)}}).json()
    t = client.post(f"/api/v1/connections/{conn['id']}/test").json()
    assert t["ok"] and t["at"] and "latency_ms" in t
    assert client.get(f"/api/v1/connections/{conn['id']}").json()["status"] == "healthy"

    b = client.get(f"/api/v1/connections/{conn['id']}/browse").json()
    keys = [i["key"] for i in b["items"]]
    assert keys == ["a.pdf", "empty.txt", "notes.exe", "sub/b.pdf", "sub/copy-of-a.pdf"]  # symlink escape hidden
    assert b["items"][0]["size"] == len(b"%PDF-1 alpha") and b["items"][0]["modified"] and not b["truncated"]
    assert [i["key"] for i in client.get(f"/api/v1/connections/{conn['id']}/browse?prefix=sub/").json()["items"]] \
        == ["sub/b.pdf", "sub/copy-of-a.pdf"]
    lim = client.get(f"/api/v1/connections/{conn['id']}/browse?limit=2").json()
    assert len(lim["items"]) == 2 and lim["truncated"]
    assert client.get(f"/api/v1/connections/{conn['id']}/browse?prefix=../").status_code == 400

    col = client.post("/api/v1/collections", json={"name": "Imported"}).json()
    r = client.post(f"/api/v1/connections/{conn['id']}/import", json={"prefix": "", "collection_id": col["id"]})
    assert r.status_code == 200, r.text
    res = r.json()
    assert sorted(d["filename"] for d in res["imported"]) == ["a.pdf", "b.pdf"]
    assert res["imported"][0]["metadata"]["source"]["connection_id"] == conn["id"]
    assert [(d["key"], d["document"]["duplicate"]) for d in res["duplicates"]] == [("sub/copy-of-a.pdf", True)]
    skipped = {s["key"]: s["reason"] for s in res["skipped"]}
    assert set(skipped) == {"empty.txt", "notes.exe"} and "Unsupported" in skipped["notes.exe"]
    assert res["sync_job"]["status"] == "partial" and res["sync_job"]["imported_count"] == 2
    assert client.get(f"/api/v1/collections/{col['id']}").json()["document_count"] == 2

    # explicit keys: traversal, absolute, symlink escape, missing → skipped, never read
    r = client.post(f"/api/v1/connections/{conn['id']}/import", json={
        "keys": ["../../outside.pdf", "/etc/passwd", "link.pdf", "nope.pdf", "sub/b.pdf"]}).json()
    assert r["imported"] == [] and [d["key"] for d in r["duplicates"]] == ["sub/b.pdf"]
    assert {s["key"] for s in r["skipped"]} == {"../../outside.pdf", "/etc/passwd", "link.pdf", "nope.pdf"}
    assert client.get("/api/v1/documents").json()["total"] == 2

    jobs = client.get(f"/api/v1/connections/{conn['id']}/sync-jobs").json()
    assert len(jobs) == 2 and jobs[0]["skipped_count"] == 4 and jobs[1]["duplicate_count"] == 1
    assert all(j["finished_at"] for j in jobs)
    assert client.get(f"/api/v1/connections/{conn['id']}/sync-jobs", headers=OTHER).status_code == 404
    assert client.post(f"/api/v1/connections/{conn['id']}/import", json={"prefix": ""},
                       headers=OTHER).status_code == 404
    assert client.post(f"/api/v1/connections/{conn['id']}/import", json={}).status_code == 422
    assert client.post(f"/api/v1/connections/{conn['id']}/import",
                       json={"keys": ["a.pdf"], "template": "nope"}).status_code == 400


def test_local_import_with_template(client, local_root, pdf_bytes, drain):
    (local_root / "invoice.pdf").write_bytes(pdf_bytes)
    conn = client.post("/api/v1/connections", json={"name": "Share", "provider": "local",
                                                    "settings": {"root": str(local_root)}}).json()
    r = client.post(f"/api/v1/connections/{conn['id']}/import",
                    json={"keys": ["invoice.pdf"], "template": "secure_document"}).json()
    doc = r["imported"][0]
    assert doc["execution_id"] and r["sync_job"]["status"] == "completed"
    drain()
    assert client.get(f"/api/v1/executions/{doc['execution_id']}").json()["status"] == "completed"


# ---------------------------------------------------------------- HTTP / URL import

@pytest.fixture
def web(monkeypatch):
    from prodoc.connectors import http as h

    seen = []

    def handler(req: httpx.Request):
        seen.append(req)
        path = req.url.path
        if path == "/files/report.pdf":
            return httpx.Response(200, content=b"%PDF-1 remote", headers={"content-type": "application/pdf"})
        if path == "/download":
            return httpx.Response(200, content=b"\x89PNG remote", headers={
                "content-type": "image/png", "content-disposition": 'attachment; filename="scan.png"'})
        if path == "/noext":
            return httpx.Response(200, content=b"%PDF-1 noext", headers={"content-type": "application/pdf"})
        if path == "/page":
            return httpx.Response(200, content=b"<html></html>", headers={"content-type": "text/html"})
        if path == "/big.pdf":
            return httpx.Response(200, content=b"x" * 5000, headers={"content-type": "application/pdf"})
        if path == "/redirect-private":
            return httpx.Response(302, headers={"location": "http://10.0.0.7/files/report.pdf"})
        if path == "/redirect-ok":
            return httpx.Response(302, headers={"location": "/files/report.pdf"})
        if path == "/private/doc.pdf":
            return httpx.Response(200, content=b"%PDF-1 private",
                                  headers={"content-type": "application/pdf"})
        return httpx.Response(404)

    dns = {"docs.example.com": ["93.184.216.34"], "rebind.example.com": ["93.184.216.35", "127.0.0.1"],
           "intranet.example.com": ["10.1.2.3"]}
    monkeypatch.setattr(h, "TRANSPORT", httpx.MockTransport(handler))
    monkeypatch.setattr(h, "resolve_host", lambda host: dns[host])
    return seen


def test_import_url_and_ssrf_guard(client, web, monkeypatch):
    col = client.post("/api/v1/collections", json={"name": "Web"}).json()
    r = client.post("/api/v1/documents/import-url", json={
        "url": "https://docs.example.com/files/report.pdf?X-Amz-Signature=tok", "collection_id": col["id"]})
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["filename"] == "report.pdf" and doc["kind"] == "pdf"
    assert doc["metadata"]["source"] == {"type": "url", "url": "https://docs.example.com/files/report.pdf"}
    assert client.get(f"/api/v1/documents/{doc['id']}/content").content == b"%PDF-1 remote"
    assert client.get(f"/api/v1/collections/{col['id']}").json()["document_count"] == 1
    dup = client.post("/api/v1/documents/import-url", json={"url": "https://docs.example.com/redirect-ok"})
    assert dup.status_code == 200 and dup.json()["duplicate"] and dup.json()["id"] == doc["id"]

    assert client.post("/api/v1/documents/import-url",
                       json={"url": "https://docs.example.com/download"}).json()["filename"] == "scan.png"
    assert client.post("/api/v1/documents/import-url",
                       json={"url": "https://docs.example.com/noext"}).json()["filename"] == "noext.pdf"

    def status(url):
        return client.post("/api/v1/documents/import-url", json={"url": url}).status_code

    n_before = len(web)
    for blocked in ("http://127.0.0.1/files/report.pdf", "http://10.0.0.5/files/report.pdf",
                    "http://[::1]/files/report.pdf", "http://169.254.169.254/latest/meta-data",
                    "http://intranet.example.com/files/report.pdf", "http://rebind.example.com/files/report.pdf",
                    "http://[::ffff:127.0.0.1]/x.pdf", "http://0.0.0.0/x.pdf"):
        assert status(blocked) == 403, blocked
    assert len(web) == n_before  # nothing was ever requested
    assert status("https://docs.example.com/redirect-private") == 403
    for bad in ("file:///etc/passwd", "ftp://docs.example.com/x.pdf", "https://user:pw@docs.example.com/x.pdf"):
        assert status(bad) == 400, bad
    assert status("https://docs.example.com/page") == 415
    assert status("https://docs.example.com/missing.pdf") == 422
    assert client.post("/api/v1/documents/import-url",
                       json={"url": "https://docs.example.com/files/report.pdf", "template": "zzz"}).status_code == 400

    settings_env(monkeypatch, PRODOC_MAX_UPLOAD_BYTES="1000")
    assert status("https://docs.example.com/big.pdf") == 413
    settings_env(monkeypatch, PRODOC_ALLOW_PRIVATE_URLS="true")
    assert status("http://127.0.0.1/private/doc.pdf") == 201


def test_http_connection_import(client, web):
    conn = client.post("/api/v1/connections", json={
        "name": "Portal", "provider": "http", "settings": {"base_url": "https://docs.example.com/"},
        "secrets": {"authorization": "Bearer s3cr3t"}}).json()
    assert conn["connection_type"] == "http" and "s3cr3t" not in str(conn)
    assert client.get(f"/api/v1/connections/{conn['id']}/browse").status_code == 400
    r = client.post(f"/api/v1/connections/{conn['id']}/import", json={
        "keys": ["files/report.pdf", "https://evil.example.org/x.pdf", "page"]}).json()
    assert [d["filename"] for d in r["imported"]] == ["report.pdf"]
    assert {s["key"] for s in r["skipped"]} == {"https://evil.example.org/x.pdf", "page"}
    sent = [q for q in web if q.url.path == "/files/report.pdf"]
    assert sent and sent[-1].headers["authorization"] == "Bearer s3cr3t"


# ---------------------------------------------------------------- S3 connector (fake boto3)

class FakeS3:
    def __init__(self, objects):
        self.objects = objects
        self.calls = []

    def list_objects_v2(self, Bucket, Prefix="", MaxKeys=1000, ContinuationToken=None):
        self.calls.append(("list", Bucket, Prefix))
        keys = sorted(k for k in self.objects if k.startswith(Prefix))
        start = int(ContinuationToken or 0)
        page = keys[start:start + 2]  # tiny pages to exercise pagination
        resp = {"Contents": [{"Key": k, "Size": len(self.objects[k]),
                              "LastModified": datetime(2026, 1, 1, tzinfo=timezone.utc)} for k in page],
                "IsTruncated": start + 2 < len(keys)}
        if resp["IsTruncated"]:
            resp["NextContinuationToken"] = str(start + 2)
        return resp

    def get_object(self, Bucket, Key):
        self.calls.append(("get", Bucket, Key))
        if Key not in self.objects:
            raise KeyError("NoSuchKey")
        return {"Body": io.BytesIO(self.objects[Key]), "ContentLength": len(self.objects[Key])}

    def head_bucket(self, Bucket):
        if Bucket != "docs":
            raise RuntimeError("404 NoSuchBucket")


def test_s3_connection_browse_import(client, monkeypatch):
    fake = FakeS3({"in/a.pdf": b"%PDF-1 s3 a", "in/dir/": b"", "in/dir/b.png": b"\x89PNG b",
                   "in/c.exe": b"MZ", "other/z.pdf": b"%PDF-1 z"})
    kwargs = {}
    mod = types.ModuleType("boto3")
    mod.client = lambda service, **kw: (kwargs.update(kw, service=service), fake)[1]
    monkeypatch.setitem(sys.modules, "boto3", mod)

    conn = client.post("/api/v1/connections", json={
        "name": "R2", "provider": "r2",
        "settings": {"endpoint_url": "https://acct.r2.cloudflarestorage.com", "bucket": "docs", "prefix": "in"},
        "secrets": {"access_key_id": "AK", "secret_access_key": "SK"}}).json()
    assert client.post(f"/api/v1/connections/{conn['id']}/test").json()["ok"] is True
    assert kwargs == {"service": "s3", "endpoint_url": "https://acct.r2.cloudflarestorage.com",
                      "region_name": "auto", "aws_access_key_id": "AK", "aws_secret_access_key": "SK"}

    b = client.get(f"/api/v1/connections/{conn['id']}/browse").json()
    assert [i["key"] for i in b["items"]] == ["a.pdf", "c.exe", "dir/b.png"]
    assert b["items"][0]["modified"].startswith("2026-01-01") and b["items"][0]["size"] == 11
    assert [i["key"] for i in client.get(f"/api/v1/connections/{conn['id']}/browse?prefix=dir/").json()["items"]] \
        == ["dir/b.png"]

    r = client.post(f"/api/v1/connections/{conn['id']}/import", json={"prefix": ""}).json()
    assert sorted(d["filename"] for d in r["imported"]) == ["a.pdf", "b.png"]
    assert [s["key"] for s in r["skipped"]] == ["c.exe"]
    r = client.post(f"/api/v1/connections/{conn['id']}/import", json={"keys": ["../other/z.pdf", "missing.pdf"]})
    assert {s["key"] for s in r.json()["skipped"]} == {"../other/z.pdf", "missing.pdf"}
    assert not any(c[0] == "get" and c[2] == "other/z.pdf" for c in fake.calls)  # prefix confinement

    bad = client.put(f"/api/v1/connections/{conn['id']}", json={
        "name": "R2", "provider": "r2",
        "settings": {"endpoint_url": "https://acct.r2.cloudflarestorage.com", "bucket": "missing"}}).json()
    assert bad["status"] == "untested" and bad["secrets_set"] == ["access_key_id", "secret_access_key"]
    h = client.post(f"/api/v1/connections/{conn['id']}/test").json()
    assert h["ok"] is False and "NoSuchBucket" in h["message"]
    assert client.get(f"/api/v1/connections/{conn['id']}/health").json()["status"] == "error"


def test_s3_without_boto3_and_sftp_stub(client, monkeypatch):
    monkeypatch.setitem(sys.modules, "boto3", None)  # import fails
    conn = client.post("/api/v1/connections", json={"name": "S3", "provider": "s3",
                                                    "settings": {"bucket": "b"}}).json()
    h = client.post(f"/api/v1/connections/{conn['id']}/test").json()
    assert h["ok"] is False and "boto3" in h["message"]
    assert client.get(f"/api/v1/connections/{conn['id']}/browse").status_code == 422
    sftp = client.post("/api/v1/connections", json={"name": "SFTP", "provider": "sftp",
                                                    "settings": {"host": "h", "username": "u"},
                                                    "secrets": {"password": "pw"}}).json()
    h = client.post(f"/api/v1/connections/{sftp['id']}/test").json()
    assert h["ok"] is False and "SFTP" in h["message"]


# ---------------------------------------------------------------- API keys

def test_api_keys(client, monkeypatch):
    team = {"X-Workspace-Id": "team-a"}
    upload(client, b"%PDF-1 team doc", "team.pdf", headers=team)
    r = client.post("/api/v1/api-keys", json={"name": "CI"}, headers=team)
    assert r.status_code == 201
    key = r.json()
    secret = key["secret"]
    assert secret.startswith("pdk_") and len(secret) >= 4 + 43 and key["prefix"] == secret[:8]
    assert key["scopes"] == ["*"] and key["id"].startswith("key_") and key["last_used_at"] is None
    listed = client.get("/api/v1/api-keys", headers=team)
    assert secret not in listed.text and listed.json()[0]["prefix"] == secret[:8]
    assert client.get("/api/v1/api-keys").json() == []  # other workspace

    auth = {"Authorization": f"Bearer {secret}"}
    docs = client.get("/api/v1/documents", headers=auth).json()  # key → team-a, no header needed
    assert [d["filename"] for d in docs["items"]] == ["team.pdf"]
    assert client.get("/api/v1/documents", headers={**auth, **team}).status_code == 200
    assert client.get("/api/v1/documents", headers={**auth, **OTHER}).status_code == 403
    assert client.get("/api/v1/api-keys", headers=auth).json()[0]["last_used_at"] is not None

    assert client.get("/api/v1/documents", headers={"Authorization": "Bearer pdk_wrong"}).status_code == 401
    assert client.get("/api/v1/documents", headers={"Authorization": f"Bearer {secret}x"}).status_code == 401
    # non-ProDoc bearer tokens (gateway-injected) are ignored in optional mode
    assert client.get("/api/v1/documents", headers={"Authorization": "Bearer eyJhbGciOi"}).status_code == 200

    assert client.delete(f"/api/v1/api-keys/{key['id']}").status_code == 404  # foreign workspace
    settings_env(monkeypatch, PRODOC_REQUIRE_API_KEY="true")
    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/documents").status_code == 401
    assert client.get("/api/v1/ocr/providers").status_code == 401
    assert client.get("/api/v1/documents", headers=team).status_code == 401
    assert client.get("/api/v1/stats", headers=auth).status_code == 200
    assert client.delete(f"/api/v1/api-keys/{key['id']}", headers=auth).status_code == 204
    assert client.get("/api/v1/documents", headers=auth).status_code == 401
    settings_env(monkeypatch, PRODOC_REQUIRE_API_KEY="false")
    revoked = client.get("/api/v1/api-keys", headers=team).json()[0]
    assert revoked["revoked_at"] and revoked["active"] is False


# ---------------------------------------------------------------- artifacts search, storage usage, modules

def test_artifact_search_usage_and_modules(client, pdf_bytes, drain):
    doc = upload(client, pdf_bytes, "invoice.pdf", template="secure_document").json()
    upload(client, b"%PDF-1 unprocessed", "other.pdf")
    drain()

    s = client.get("/api/v1/artifacts/search").json()
    all_arts = client.get("/api/v1/artifacts").json()  # legacy plain list still works
    assert isinstance(all_arts, list) and s["total"] == len(all_arts) > 4
    assert all(i["document_filename"] == "invoice.pdf" and i["download_url"] for i in s["items"])
    page = client.get("/api/v1/artifacts/search?limit=2&offset=1").json()
    assert page["total"] == s["total"] and [i["id"] for i in page["items"]] == [i["id"] for i in s["items"][1:3]]
    pii = client.get("/api/v1/artifacts/search?q=pii-report").json()
    assert [i["artifact_type"] for i in pii["items"]] == ["pii_report"]
    assert client.get("/api/v1/artifacts/search?q=INVOICE").json()["total"] == s["total"]  # filename match
    assert client.get("/api/v1/artifacts/search?q=%25").json()["total"] == 0  # LIKE wildcards escaped
    red = client.get("/api/v1/artifacts/search?engine_id=redact&format=pdf").json()
    assert red["total"] == 1 and red["items"][0]["artifact_type"] == "redacted_document"
    assert client.get(f"/api/v1/artifacts/search?document_id={doc['id']}&artifact_type=markdown").json()["total"] == 1
    assert client.get("/api/v1/artifacts/search", headers=OTHER).json() == {"items": [], "total": 0}

    u = client.get("/api/v1/storage/usage").json()
    assert u["document_count"] == 2 and u["originals_bytes"] == len(pdf_bytes) + len(b"%PDF-1 unprocessed")
    assert u["artifact_count"] == s["total"]
    assert u["artifact_bytes"] == sum(a["size_bytes"] for a in all_arts)
    assert u["total_bytes"] == u["artifact_bytes"] + u["originals_bytes"]
    assert sum(g["bytes"] for g in u["by_artifact_type"]) == u["artifact_bytes"]
    assert sum(g["count"] for g in u["by_engine"]) == u["artifact_count"]
    assert {g["engine_id"] for g in u["by_engine"]} >= {"ocr", "pii", "redact"}
    assert client.get("/api/v1/storage/usage", headers=OTHER).json()["total_bytes"] == 0

    p = client.get("/api/v1/modules/pii").json()
    assert p["engine_ids"] == ["pii", "redact"] and p["documents_total"] == 2
    assert p["documents_processed"] == 1 and p["documents_pending"] == 0 and p["documents_unprocessed"] == 1
    assert p["jobs"] == {"pending": 0, "running": 0, "completed": 2, "failed": 0}
    assert {j["engine_id"] for j in p["recent_jobs"]} == {"pii", "redact"}
    assert {"EMAIL", "AADHAAR", "PAN"} <= set(p["extra"]["entities_by_type"])
    assert p["extra"]["documents_with_pii"] == 1 and p["extra"]["redacted_documents"] == 1

    o = client.get("/api/v1/modules/ocr").json()
    assert o["jobs"]["completed"] == 1 and o["extra"]["pages_total"] == 2
    assert o["extra"]["pages_ocred"] == 0 and o["extra"]["providers_used"] == {"native": 1}

    t = client.get("/api/v1/modules/translation").json()
    assert t["engine_ids"] == ["translate"] and t["documents_processed"] == 0 and t["recent_jobs"] == []
    assert t["extra"] == {}
    assert client.get("/api/v1/modules/nope").status_code == 404
    mods = client.get("/api/v1/modules").json()
    assert [m["module"] for m in mods] == ["ocr", "pii", "translation", "vision", "media", "conversion"]
    assert "recent_jobs" not in mods[0] and mods[1]["documents_processed"] == 1
    assert client.get("/api/v1/modules/pii", headers=OTHER).json()["documents_total"] == 0
