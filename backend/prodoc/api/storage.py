"""Storage Manager views (plan §18.3, §22): artifact search with paging, and storage usage.
Router must be included before the artifacts router so /artifacts/search isn't taken as an artifact id."""

from fastapi import APIRouter, Query
from sqlalchemy import func, or_, select

from prodoc.api.deps import DB, WS, artifact_out
from prodoc.models import Artifact, Document

router = APIRouter(prefix="/api/v1", tags=["storage"])


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


@router.get("/artifacts/search")
def search_artifacts(session: DB, ws: WS, document_id: str | None = None, artifact_type: str | None = None,
                     engine_id: str | None = None, format: str | None = None, q: str | None = None,
                     limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)):
    stmt = (select(Artifact, Document.filename).join(Document, Document.id == Artifact.document_id)
            .where(Artifact.workspace_id == ws.id))
    if document_id:
        stmt = stmt.where(Artifact.document_id == document_id)
    if artifact_type:
        stmt = stmt.where(Artifact.artifact_type == artifact_type)
    if engine_id:
        stmt = stmt.where(Artifact.engine_id == engine_id)
    if format:
        stmt = stmt.where(Artifact.format == format.lower().lstrip("."))
    if q:
        pat = _like(q.strip())
        stmt = stmt.where(or_(Artifact.path.ilike(pat, escape="\\"), Document.filename.ilike(pat, escape="\\")))
    total = session.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = session.execute(stmt.order_by(Artifact.created_at.desc(), Artifact.id).limit(limit).offset(offset))
    items = [{**artifact_out(a).model_dump(), "document_filename": fn} for a, fn in rows]
    return {"items": items, "total": total}


@router.get("/storage/usage")
def storage_usage(session: DB, ws: WS):
    arts = select(Artifact).where(Artifact.workspace_id == ws.id).subquery()
    art_count, art_bytes = session.execute(
        select(func.count(), func.coalesce(func.sum(arts.c.size_bytes), 0))).one()
    doc_count, doc_bytes = session.execute(
        select(func.count(), func.coalesce(func.sum(Document.size_bytes), 0)).where(Document.workspace_id == ws.id)
    ).one()

    def group(col, name):
        rows = session.execute(select(col, func.count(), func.coalesce(func.sum(arts.c.size_bytes), 0))
                               .group_by(col).order_by(func.sum(arts.c.size_bytes).desc()))
        return [{name: k, "count": n, "bytes": int(b)} for k, n, b in rows]

    return {
        "total_bytes": int(art_bytes) + int(doc_bytes),
        "artifact_bytes": int(art_bytes),
        "originals_bytes": int(doc_bytes),
        "artifact_count": art_count,
        "document_count": doc_count,
        "by_artifact_type": group(arts.c.artifact_type, "artifact_type"),
        "by_engine": group(arts.c.engine_id, "engine_id"),
    }
