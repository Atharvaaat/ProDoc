import asyncio
import json
from pathlib import PurePath

import pymupdf
from fastapi import APIRouter, File, Form, HTTPException, Query, Request, Response, UploadFile
from sqlalchemy import func, select

from prodoc.api.deps import DB, WS, artifact_out, get_owned
from prodoc.artifacts.manager import ArtifactManager
from prodoc.core.config import get_settings
from prodoc.core.filetypes import extension, kind_for
from prodoc.core.hashing import sha256
from prodoc.core.ids import new_id
from prodoc.engines.base import EngineError
from prodoc.models import Artifact, Document, Workflow
from prodoc.orchestration import workflows
from prodoc.schemas.api import ArtifactOut, DocumentOut
from prodoc.storage import ObjectNotFound, get_storage

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


def _safe_name(name: str) -> str:
    base = PurePath(name.replace("\\", "/")).name.strip() or "upload"
    return "".join(c if c.isalnum() or c in "._- ()" else "_" for c in base)[:200]


def check_template(template: str | None) -> None:
    if template and template not in workflows.TEMPLATES:
        raise HTTPException(400, f"Unknown template '{template}'")


def check_collection(session, ws, collection_id: str | None):
    if not collection_id:
        return None
    from prodoc.models import Collection

    return get_owned(session, Collection, collection_id, ws, "collection")


def _add_to_collection(session, collection, document_id: str) -> None:
    from prodoc.models import CollectionDocument

    if collection is not None and session.get(CollectionDocument, (collection.id, document_id)) is None:
        session.add(CollectionDocument(collection_id=collection.id, document_id=document_id))


async def ingest(session, ws, data: bytes, filename: str, content_type: str | None, *,
                 template: str | None = None, collection_id: str | None = None,
                 metadata: dict | None = None) -> DocumentOut:
    """Shared ingestion core (upload, URL import, connection import): type/size checks, checksum dedup,
    storage, optional collection membership and template execution. Commits; `.duplicate` marks dedup
    hits. Raises HTTPException (415/413/400/404/422). Callers notify the job runner."""
    filename = _safe_name(filename or "upload")
    kind = kind_for(filename)
    if kind is None:
        raise HTTPException(415, f"Unsupported file type: .{extension(filename) or '?'}")
    if len(data) > get_settings().max_upload_bytes:
        raise HTTPException(413, "File too large")
    if not data:
        raise HTTPException(400, "Empty file")
    check_template(template)
    collection = check_collection(session, ws, collection_id)

    checksum = sha256(data)
    existing = session.scalar(select(Document).where(Document.workspace_id == ws.id, Document.checksum == checksum))
    if existing:
        if collection is not None:
            _add_to_collection(session, collection, existing.id)
            session.commit()
        out = DocumentOut.model_validate(existing)
        out.duplicate = True
        return out

    doc_id = new_id("doc")
    key = f"{ws.id}/{doc_id}/original/{filename}"
    ctype = content_type or "application/octet-stream"
    await get_storage().upload(data, key, ctype, {"document_id": doc_id})
    doc = Document(id=doc_id, workspace_id=ws.id, filename=filename, content_type=ctype, kind=kind,
                   size_bytes=len(data), checksum=checksum, object_key=key, metadata_=metadata or {})
    session.add(doc)
    session.flush()
    _add_to_collection(session, collection, doc.id)
    execution_id = None
    if template:
        t = workflows.TEMPLATES[template]
        wf = session.scalar(select(Workflow).where(Workflow.workspace_id == ws.id, Workflow.name == t["name"]))
        if wf is None:
            wf = Workflow(id=new_id("wf"), workspace_id=ws.id, name=t["name"], description=t["description"],
                          definition=t["definition"])
            session.add(wf)
            session.flush()
        try:
            execution_id = workflows.execute(session, wf, doc).id
        except EngineError as e:
            session.rollback()
            await get_storage().delete(key)
            raise HTTPException(422, str(e)) from e
    session.commit()
    out = DocumentOut.model_validate(doc)
    out.execution_id = execution_id
    return out


@router.post("", status_code=201, response_model=DocumentOut)
async def upload_document(request: Request, response: Response, session: DB, ws: WS,
                          file: UploadFile = File(...), template: str | None = Form(None),
                          collection_id: str | None = Form(None)):
    filename = _safe_name(file.filename or "upload")
    if kind_for(filename) is None:
        raise HTTPException(415, f"Unsupported file type: .{extension(filename) or '?'}")
    limit = get_settings().max_upload_bytes
    data = await file.read(limit + 1)
    out = await ingest(session, ws, data, filename, file.content_type, template=template,
                       collection_id=collection_id)
    if out.duplicate:
        response.status_code = 200
    else:
        request.app.state.notify_runner()
    return out


@router.get("")
def list_documents(session: DB, ws: WS, limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                   collection_id: str | None = None):
    q = select(Document).where(Document.workspace_id == ws.id)
    if collection_id:
        from prodoc.models import CollectionDocument

        check_collection(session, ws, collection_id)
        q = q.where(Document.id.in_(select(CollectionDocument.document_id)
                                    .where(CollectionDocument.collection_id == collection_id)))
    total = session.scalar(select(func.count()).select_from(q.subquery()))
    items = session.scalars(q.order_by(Document.created_at.desc()).limit(limit).offset(offset)).all()
    return {"items": [DocumentOut.model_validate(d) for d in items], "total": total}


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: str, session: DB, ws: WS):
    return get_owned(session, Document, document_id, ws, "document")


@router.delete("/{document_id}", status_code=204)
async def delete_document(document_id: str, session: DB, ws: WS):
    doc = get_owned(session, Document, document_id, ws, "document")
    keys = [(doc.connection_id, doc.object_key)] + [(a.connection_id, a.object_key) for a in doc.artifacts]
    session.delete(doc)
    session.commit()
    for conn, key in keys:
        await get_storage(conn).delete(key)


@router.get("/{document_id}/content")
async def get_content(document_id: str, session: DB, ws: WS):
    doc = get_owned(session, Document, document_id, ws, "document")
    data = await get_storage(doc.connection_id).download(doc.object_key)
    return Response(data, media_type=doc.content_type,
                    headers={"Content-Disposition": f'inline; filename="{doc.filename}"'})


def _render(data: bytes, filename: str, page: int, zoom: float) -> bytes:
    with pymupdf.open(stream=data, filetype=extension(filename) or None) as pdf:
        if not 1 <= page <= pdf.page_count:
            raise HTTPException(404, f"page {page} out of range (1..{pdf.page_count})")
        return pdf[page - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("png")


@router.get("/{document_id}/preview", responses={200: {"content": {"image/png": {}}}})
async def preview(document_id: str, session: DB, ws: WS, page: int = Query(1, ge=1),
                  zoom: float = Query(1.5, gt=0.1, le=4)):
    doc = get_owned(session, Document, document_id, ws, "document")
    if doc.kind == "video":  # poster frame: ?page=N → frame at (N-1) * 10 s
        from prodoc.engines.media.ffmpeg import poster_frame

        data = await get_storage(doc.connection_id).download(doc.object_key)
        try:
            png = await asyncio.to_thread(poster_frame, data, doc.filename, page)
        except EngineError as e:
            raise HTTPException(422, f"Could not render preview: {e}") from e
        if png is None:
            raise HTTPException(404, f"frame {page} is past the end of the video")
        return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=300"})
    if doc.kind not in ("pdf", "image", "ebook", "text"):
        raise HTTPException(415, f"No preview for {doc.kind} files yet")
    data = await get_storage(doc.connection_id).download(doc.object_key)
    try:
        png = await asyncio.to_thread(_render, data, doc.filename, page, zoom)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(422, f"Could not render preview: {e}") from e
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=300"})


@router.get("/{document_id}/model")
async def document_model(document_id: str, session: DB, ws: WS):
    get_owned(session, Document, document_id, ws, "document")
    art = ArtifactManager(session).latest(document_id, "document_model")
    if art is None:
        raise HTTPException(404, "No document model yet — run the 'ocr' engine first.")
    try:
        return json.loads(await ArtifactManager.read(art))
    except ObjectNotFound:
        raise HTTPException(410, "Document model object missing from storage") from None


@router.get("/{document_id}/artifacts", response_model=list[ArtifactOut])
def document_artifacts(document_id: str, session: DB, ws: WS):
    get_owned(session, Document, document_id, ws, "document")
    arts = session.scalars(select(Artifact).where(Artifact.document_id == document_id)
                           .order_by(Artifact.created_at.desc())).all()
    return [artifact_out(a) for a in arts]
