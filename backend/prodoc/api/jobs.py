from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import func, select

from prodoc.api.deps import DB, WS, artifact_out, get_owned
from prodoc.engines.base import EngineError
from prodoc.models import Artifact, ProcessingJob
from prodoc.orchestration.jobs import retry
from prodoc.schemas.api import JobOut

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])


@router.get("")
def list_jobs(session: DB, ws: WS, document_id: str | None = None, status: str | None = None,
              limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0)):
    q = select(ProcessingJob).where(ProcessingJob.workspace_id == ws.id)
    if document_id:
        q = q.where(ProcessingJob.document_id == document_id)
    if status:
        q = q.where(ProcessingJob.status == status)
    total = session.scalar(select(func.count()).select_from(q.subquery()))
    items = session.scalars(q.order_by(ProcessingJob.created_at.desc()).limit(limit).offset(offset)).all()
    return {"items": [JobOut.model_validate(j) for j in items], "total": total}


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: str, session: DB, ws: WS):
    return get_owned(session, ProcessingJob, job_id, ws, "job")


@router.get("/{job_id}/result")
def job_result(job_id: str, session: DB, ws: WS):
    job = get_owned(session, ProcessingJob, job_id, ws, "job")
    arts = session.scalars(select(Artifact).where(Artifact.job_id == job.id)).all()
    return {"job_id": job.id, "status": job.status, "result": job.result, "error": job.error,
            "artifacts": [artifact_out(a) for a in arts]}


@router.post("/{job_id}/retry", response_model=JobOut)
def retry_job(job_id: str, request: Request, session: DB, ws: WS):
    job = get_owned(session, ProcessingJob, job_id, ws, "job")
    try:
        retry(session, job)
    except EngineError as e:
        raise HTTPException(409, str(e)) from e
    session.commit()
    request.app.state.notify_runner()
    return job
