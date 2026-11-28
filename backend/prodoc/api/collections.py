"""Collections (plan §24): named, workspace-scoped groups of documents (many-to-many)."""

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from prodoc.api.deps import DB, WS, get_owned
from prodoc.core.ids import new_id
from prodoc.models import Collection, CollectionDocument, Document
from prodoc.schemas.api import DocumentOut

router = APIRouter(prefix="/api/v1/collections", tags=["collections"])


class CollectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str = Field("", max_length=10_000)
    color: str | None = Field(None, max_length=32)


class AddDocuments(BaseModel):
    document_ids: list[str] = Field(min_length=1, max_length=1000)


def _count(session, collection_id: str) -> int:
    return session.scalar(select(func.count()).select_from(CollectionDocument)
                          .where(CollectionDocument.collection_id == collection_id)) or 0


def _out(c: Collection, count: int) -> dict[str, Any]:
    return {"id": c.id, "name": c.name, "description": c.description or "", "color": c.color,
            "document_count": count, "created_at": c.created_at, "updated_at": c.updated_at}


@router.get("")
def list_collections(session: DB, ws: WS, document_id: str | None = None):
    counts = (select(CollectionDocument.collection_id, func.count().label("n"))
              .group_by(CollectionDocument.collection_id).subquery())
    q = (select(Collection, func.coalesce(counts.c.n, 0))
         .outerjoin(counts, counts.c.collection_id == Collection.id)
         .where(Collection.workspace_id == ws.id))
    if document_id:
        q = q.where(Collection.id.in_(select(CollectionDocument.collection_id)
                                      .where(CollectionDocument.document_id == document_id)))
    return [_out(c, n) for c, n in session.execute(q.order_by(Collection.name, Collection.created_at))]


@router.post("", status_code=201)
def create_collection(body: CollectionIn, session: DB, ws: WS):
    c = Collection(id=new_id("col"), workspace_id=ws.id, name=body.name.strip(), description=body.description,
                   color=body.color)
    session.add(c)
    session.commit()
    return _out(c, 0)


@router.get("/{collection_id}")
def get_collection(collection_id: str, session: DB, ws: WS):
    c = get_owned(session, Collection, collection_id, ws, "collection")
    return _out(c, _count(session, c.id))


@router.put("/{collection_id}")
def update_collection(collection_id: str, body: CollectionIn, session: DB, ws: WS):
    c = get_owned(session, Collection, collection_id, ws, "collection")
    c.name, c.description, c.color = body.name.strip(), body.description, body.color
    session.commit()
    return _out(c, _count(session, c.id))


@router.delete("/{collection_id}", status_code=204)
def delete_collection(collection_id: str, session: DB, ws: WS):
    c = get_owned(session, Collection, collection_id, ws, "collection")
    session.query(CollectionDocument).filter(CollectionDocument.collection_id == c.id).delete()
    session.delete(c)
    session.commit()


@router.post("/{collection_id}/documents")
def add_documents(collection_id: str, body: AddDocuments, session: DB, ws: WS):
    c = get_owned(session, Collection, collection_id, ws, "collection")
    ids = list(dict.fromkeys(body.document_ids))
    found = set(session.scalars(select(Document.id).where(Document.id.in_(ids), Document.workspace_id == ws.id)))
    missing = [i for i in ids if i not in found]
    if missing:
        raise HTTPException(404, f"document(s) not found: {missing[:20]}")
    have = set(session.scalars(select(CollectionDocument.document_id).where(
        CollectionDocument.collection_id == c.id, CollectionDocument.document_id.in_(ids))))
    new = [i for i in ids if i not in have]
    session.add_all(CollectionDocument(collection_id=c.id, document_id=i) for i in new)
    session.commit()
    return {"added": len(new), "already_present": len(ids) - len(new), "document_count": _count(session, c.id)}


@router.delete("/{collection_id}/documents/{document_id}", status_code=204)
def remove_document(collection_id: str, document_id: str, session: DB, ws: WS):
    c = get_owned(session, Collection, collection_id, ws, "collection")
    link = session.get(CollectionDocument, (c.id, document_id))
    if link is None:
        raise HTTPException(404, "document not in collection")
    session.delete(link)
    session.commit()


@router.get("/{collection_id}/documents")
def collection_documents(collection_id: str, session: DB, ws: WS, limit: int = Query(50, ge=1, le=500),
                         offset: int = Query(0, ge=0)):
    c = get_owned(session, Collection, collection_id, ws, "collection")
    q = (select(Document).join(CollectionDocument, CollectionDocument.document_id == Document.id)
         .where(CollectionDocument.collection_id == c.id, Document.workspace_id == ws.id))
    total = session.scalar(select(func.count()).select_from(q.subquery()))
    items = session.scalars(q.order_by(CollectionDocument.added_at.desc()).limit(limit).offset(offset)).all()
    return {"items": [DocumentOut.model_validate(d) for d in items], "total": total}
