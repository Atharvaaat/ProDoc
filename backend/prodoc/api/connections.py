"""Connections (plan §16, §18.1, §18.4, §22): external data sources with encrypted credentials, health
checks, browsing and import into ProDoc documents (same dedup/type/size rules as upload), plus URL import."""

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select

from prodoc import connectors
from prodoc.api.deps import DB, WS, get_owned
from prodoc.api.documents import check_collection, check_template, ingest
from prodoc.connectors import ConnectorError
from prodoc.connectors import http as http_conn
from prodoc.core.config import get_settings
from prodoc.core.db import utcnow
from prodoc.core.ids import new_id
from prodoc.core.secrets import decrypt, encrypt
from prodoc.models import DataConnection, DataSyncJob
from prodoc.schemas.api import DocumentOut

router = APIRouter(prefix="/api/v1", tags=["connections"])

MAX_IMPORT = 500
MAX_BROWSE = 1000


class ConnectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    provider: str
    connection_type: str | None = None  # optional; must match the provider's if given
    settings: dict[str, Any] = Field(default_factory=dict)
    secrets: dict[str, str | None] | None = None  # omitted key = keep; null/"" = remove


class ImportIn(BaseModel):
    keys: list[str] | None = Field(None, max_length=MAX_IMPORT)
    prefix: str | None = None
    template: str | None = None
    collection_id: str | None = None
    limit: int = Field(MAX_IMPORT, ge=1, le=MAX_IMPORT)  # cap for prefix imports

    @model_validator(mode="after")
    def _one(self):
        if not self.keys and self.prefix is None:
            raise ValueError("give 'keys' or 'prefix'")
        return self


class UrlImportIn(BaseModel):
    url: str = Field(min_length=1, max_length=4096)
    template: str | None = None
    collection_id: str | None = None


def _err(e: ConnectorError) -> HTTPException:
    return HTTPException(e.status, str(e))


def _out(c: DataConnection) -> dict[str, Any]:
    return {"id": c.id, "name": c.name, "provider": c.provider, "connection_type": c.connection_type,
            "settings": c.settings or {}, "secrets_set": c.secrets_set or [], "status": c.status,
            "last_health": c.last_health, "created_at": c.created_at, "updated_at": c.updated_at}


def _sync_out(j: DataSyncJob) -> dict[str, Any]:
    return {"id": j.id, "connection_id": j.connection_id, "mode": j.mode, "status": j.status, "params": j.params,
            "objects_seen": j.objects_seen, "imported_count": j.imported_count,
            "duplicate_count": j.duplicate_count, "skipped_count": j.skipped_count, "error": j.error,
            "started_at": j.started_at, "finished_at": j.finished_at}


def _apply(conn: DataConnection, body: ConnectionIn) -> None:
    try:
        provider = connectors.get_provider(body.provider)
    except ConnectorError as e:
        raise HTTPException(422, str(e)) from None
    if body.connection_type and body.connection_type != provider.connection_type:
        raise HTTPException(422, f"provider '{body.provider}' is a '{provider.connection_type}' connection")
    schema = provider.settings_schema
    secret_keys = {k for k, f in schema.items() if f.secret}
    unknown = set(body.settings) - (set(schema) - secret_keys)
    if unknown:
        raise HTTPException(422, f"Unknown or secret settings field(s) {sorted(unknown)} — secrets go in 'secrets'.")
    if body.secrets and set(body.secrets) - secret_keys:
        raise HTTPException(422, f"Unknown secret field(s) {sorted(set(body.secrets) - secret_keys)}")
    secrets = decrypt(conn.secrets_ciphertext) if conn.provider == body.provider else {}
    for k, v in (body.secrets or {}).items():
        if v is None or v == "":
            secrets.pop(k, None)
        else:
            secrets[k] = v
    try:
        provider.resolve(body.settings, secrets)  # required fields
        if body.provider == "local":
            from prodoc.connectors.local import check_root

            check_root(body.settings.get("root", ""))
    except ConnectorError as e:
        raise HTTPException(422 if e.status != 403 else 403, str(e)) from None
    conn.name, conn.provider, conn.connection_type = body.name, body.provider, provider.connection_type
    conn.settings = body.settings
    conn.secrets_ciphertext, conn.secrets_set = encrypt(secrets), sorted(secrets)


def _connector(conn: DataConnection):
    try:
        return connectors.for_connection(conn)
    except ConnectorError as e:
        raise _err(e) from None


@router.get("/connections/providers")
def connection_providers():
    return connectors.catalog()


@router.get("/connections")
def list_connections(session: DB, ws: WS):
    q = select(DataConnection).where(DataConnection.workspace_id == ws.id).order_by(DataConnection.created_at)
    return [_out(c) for c in session.scalars(q)]


@router.post("/connections", status_code=201)
def create_connection(body: ConnectionIn, session: DB, ws: WS):
    conn = DataConnection(id=new_id("conn"), workspace_id=ws.id, name=body.name, provider=body.provider,
                          connection_type="", settings={}, status="untested")
    _apply(conn, body)
    session.add(conn)
    session.commit()
    return _out(conn)


@router.get("/connections/{connection_id}")
def get_connection(connection_id: str, session: DB, ws: WS):
    return _out(get_owned(session, DataConnection, connection_id, ws, "connection"))


@router.put("/connections/{connection_id}")
def update_connection(connection_id: str, body: ConnectionIn, session: DB, ws: WS):
    conn = get_owned(session, DataConnection, connection_id, ws, "connection")
    _apply(conn, body)
    conn.status, conn.last_health = "untested", None
    session.commit()
    return _out(conn)


@router.delete("/connections/{connection_id}", status_code=204)
def delete_connection(connection_id: str, session: DB, ws: WS):
    conn = get_owned(session, DataConnection, connection_id, ws, "connection")
    session.query(DataSyncJob).filter(DataSyncJob.connection_id == conn.id).delete()
    session.delete(conn)
    session.commit()


@router.post("/connections/{connection_id}/test")
async def test_connection(connection_id: str, session: DB, ws: WS):
    conn = get_owned(session, DataConnection, connection_id, ws, "connection")
    try:
        result = await connectors.for_connection(conn).health_check()
    except ConnectorError as e:
        result = {"ok": False, "message": str(e), "latency_ms": 0}
    result["at"] = utcnow().isoformat()
    conn.last_health, conn.status = result, "healthy" if result["ok"] else "error"
    session.commit()
    return result


@router.get("/connections/{connection_id}/health")
def connection_health(connection_id: str, session: DB, ws: WS):
    conn = get_owned(session, DataConnection, connection_id, ws, "connection")
    return {"status": conn.status, "last_health": conn.last_health}


@router.get("/connections/{connection_id}/browse")
async def browse(connection_id: str, session: DB, ws: WS, prefix: str = "",
                 limit: int = Query(200, ge=1, le=MAX_BROWSE)):
    conn = get_owned(session, DataConnection, connection_id, ws, "connection")
    try:
        objs, truncated = await _connector(conn).list_objects(prefix or None, limit)
    except ConnectorError as e:
        raise _err(e) from None
    return {"prefix": prefix, "items": [o.as_dict() for o in objs], "truncated": truncated}


@router.post("/connections/{connection_id}/import")
async def import_objects(connection_id: str, body: ImportIn, request: Request, session: DB, ws: WS):
    conn = get_owned(session, DataConnection, connection_id, ws, "connection")
    check_template(body.template)
    check_collection(session, ws, body.collection_id)
    connector = _connector(conn)
    job = DataSyncJob(id=new_id("sync"), workspace_id=ws.id, connection_id=conn.id, mode="manual",
                      status="running", params={"keys": len(body.keys or []), "prefix": body.prefix,
                                                "template": body.template, "collection_id": body.collection_id})
    session.add(job)
    session.commit()
    imported: list[DocumentOut] = []
    duplicates: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    max_bytes = get_settings().max_upload_bytes
    try:
        if body.keys:
            keys = list(dict.fromkeys(body.keys))
        else:
            objs, _ = await connector.list_objects(body.prefix or None, body.limit)
            keys = [o.key for o in objs]
        job.objects_seen = len(keys)
        for key in keys:
            try:
                if isinstance(connector, http_conn.HttpConnector):
                    f = await connector.fetch(key, max_bytes)
                    data, name, ctype = f.data, f.filename, f.content_type
                    source = {"type": "connection", "connection_id": conn.id, "provider": conn.provider,
                              "key": http_conn.redact_url(f.url)}
                else:
                    data = await connector.read(key, max_bytes)
                    name, ctype = key.rsplit("/", 1)[-1], None
                    source = {"type": "connection", "connection_id": conn.id, "provider": conn.provider,
                              "key": key}
                if ctype is None:
                    import mimetypes

                    ctype = mimetypes.guess_type(name)[0]
                out = await ingest(session, ws, data, name, ctype, template=body.template,
                                   collection_id=body.collection_id, metadata={"source": source})
            except ConnectorError as e:
                skipped.append({"key": key, "reason": str(e)})
                continue
            except HTTPException as e:
                skipped.append({"key": key, "reason": str(e.detail)})
                continue
            if out.duplicate:
                duplicates.append({"key": key, "document": out})
            else:
                imported.append(out)
        job.status = "partial" if skipped else "completed"
    except ConnectorError as e:
        job.status, job.error = "failed", str(e)
    except Exception as e:  # record, then surface
        session.rollback()
        job.status, job.error = "failed", f"{type(e).__name__}: {e}"
        job.finished_at = utcnow()
        session.merge(job)
        session.commit()
        raise
    job.imported_count, job.duplicate_count, job.skipped_count = len(imported), len(duplicates), len(skipped)
    job.finished_at = utcnow()
    session.merge(job)
    session.commit()
    if imported:
        request.app.state.notify_runner()
    if job.status == "failed":
        raise HTTPException(422, job.error)
    return {"sync_job": _sync_out(job), "imported": imported, "duplicates": duplicates, "skipped": skipped}


@router.get("/connections/{connection_id}/sync-jobs")
def sync_jobs(connection_id: str, session: DB, ws: WS, limit: int = Query(50, ge=1, le=500)):
    conn = get_owned(session, DataConnection, connection_id, ws, "connection")
    q = (select(DataSyncJob).where(DataSyncJob.connection_id == conn.id)
         .order_by(DataSyncJob.started_at.desc()).limit(limit))
    return [_sync_out(j) for j in session.scalars(q)]


@router.post("/documents/import-url", status_code=201, response_model=DocumentOut)
async def import_url(body: UrlImportIn, request: Request, response: Response, session: DB, ws: WS):
    check_template(body.template)
    check_collection(session, ws, body.collection_id)
    try:
        f = await http_conn.fetch(body.url.strip(), get_settings().max_upload_bytes)
    except ConnectorError as e:
        raise _err(e) from None
    out = await ingest(session, ws, f.data, f.filename, f.content_type, template=body.template,
                       collection_id=body.collection_id,
                       metadata={"source": {"type": "url", "url": http_conn.redact_url(f.url)}})
    if out.duplicate:
        response.status_code = 200
    else:
        request.app.state.notify_runner()
    return out
