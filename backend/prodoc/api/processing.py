from fastapi import APIRouter, HTTPException, Request

from prodoc.api.deps import DB, WS, get_owned
from prodoc.engines.base import EngineError
from prodoc.engines.registry import all_engines
from prodoc.models import Document
from prodoc.orchestration.jobs import enqueue
from prodoc.schemas.api import JobOut, ProcessRequest

router = APIRouter(prefix="/api/v1", tags=["processing"])


@router.get("/engines")
def list_engines():
    return [e.get_capabilities() for e in all_engines()]


@router.post("/process/{engine_id}", status_code=202, response_model=JobOut)
def process(engine_id: str, body: ProcessRequest, request: Request, session: DB, ws: WS):
    """Async by design: returns a job immediately; poll /jobs/{id} for progress (plan §9)."""
    doc = get_owned(session, Document, body.document_id, ws, "document")
    try:
        job = enqueue(session, doc, engine_id, provider=body.provider, config=body.config)
    except EngineError as e:
        raise HTTPException(422, str(e)) from e
    session.commit()
    request.app.state.notify_runner()
    return job
