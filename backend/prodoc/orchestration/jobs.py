"""Database-backed job runner. Jobs form a DAG via `depends_on`; a pending job becomes runnable
when all its dependencies completed, and fails fast if any of them failed. Claiming uses a
conditional UPDATE so several workers can share one database safely.

Swap-in point: the plan's Temporal/Ray layer replaces `JobRunner` without changing the API or engines."""

import asyncio
import logging
import traceback
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from prodoc.core.db import SessionLocal, utcnow
from prodoc.core.ids import new_id
from prodoc.engines.base import EngineError, JobContext
from prodoc.engines.registry import get_engine
from prodoc.models import Document, ProcessingJob
from prodoc.storage import get_storage

log = logging.getLogger("prodoc.jobs")

TERMINAL = {"completed", "failed"}


def enqueue(session: Session, document: Document, engine_id: str, *, provider: str | None = None,
            config: dict[str, Any] | None = None, depends_on: list[str] | None = None,
            workflow_execution_id: str | None = None, node_id: str | None = None,
            max_attempts: int = 3) -> ProcessingJob:
    """Validate up front (unknown engine/provider, unsupported input) so callers get a 4xx, not a failed job."""
    engine = get_engine(engine_id)
    engine.validate_input(document)
    provider = engine.resolve_provider(provider)
    job = ProcessingJob(
        id=new_id("job"), workspace_id=document.workspace_id, document_id=document.id,
        engine_id=engine_id, engine_version=engine.info.version, provider=provider, config=config or {},
        depends_on=depends_on or [], workflow_execution_id=workflow_execution_id, node_id=node_id,
        max_attempts=max_attempts, status="pending",
    )
    session.add(job)
    session.flush()
    return job


def retry(session: Session, job: ProcessingJob) -> ProcessingJob:
    if job.status != "failed":
        raise EngineError(f"Only failed jobs can be retried (job is {job.status}).")
    job.status, job.error, job.attempts, job.finished_at = "pending", None, 0, None
    # Re-open downstream jobs that failed only because this one did.
    for child in session.scalars(select(ProcessingJob).where(ProcessingJob.status == "failed")):
        if job.id in (child.depends_on or []) and (child.error or "").startswith("Upstream job"):
            retry(session, child)
    return job


def _claim_next(session: Session) -> str | None:
    pending = session.scalars(
        select(ProcessingJob).where(ProcessingJob.status == "pending").order_by(ProcessingJob.created_at)
    ).all()
    # One job at a time per document: engines enrich the same Document Model, so concurrent jobs on
    # one document would lose each other's updates. Different documents still run in parallel.
    busy = set(session.scalars(select(ProcessingJob.document_id).where(ProcessingJob.status == "running")))
    for job in pending:
        if job.document_id in busy:
            continue
        if job.depends_on:
            deps = {j.id: j.status for j in session.scalars(
                select(ProcessingJob).where(ProcessingJob.id.in_(job.depends_on)))}
            bad = [d for d in job.depends_on if deps.get(d) == "failed" or d not in deps]
            if bad:
                job.status, job.finished_at = "failed", utcnow()
                job.error = f"Upstream job {bad[0]} failed or is missing."
                session.commit()
                continue
            if any(deps[d] != "completed" for d in job.depends_on):
                continue
        claimed = session.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job.id, ProcessingJob.status == "pending")
            .values(status="running", started_at=utcnow(), attempts=ProcessingJob.attempts + 1)
        ).rowcount
        session.commit()
        if claimed:
            # Guard against a concurrent worker claiming another job for the same document.
            others = session.scalar(select(ProcessingJob.id).where(
                ProcessingJob.document_id == job.document_id, ProcessingJob.status == "running",
                ProcessingJob.id != job.id).limit(1))
            if others:
                session.execute(update(ProcessingJob).where(ProcessingJob.id == job.id).values(
                    status="pending", started_at=None, attempts=ProcessingJob.attempts - 1))
                session.commit()
                busy.add(job.document_id)
                continue
            return job.id
    return None


async def run_job(job_id: str) -> None:
    session = SessionLocal()
    ctx = None
    try:
        job = session.get(ProcessingJob, job_id)
        document = session.get(Document, job.document_id)
        engine = get_engine(job.engine_id)
        ctx = JobContext(session, document, job.id, engine, job.provider, job.config or {})
        result = await engine.process(ctx)
        job.status, job.finished_at, job.error = "completed", utcnow(), None
        job.result = {**result.summary, "artifact_ids": result.artifact_ids}
        session.commit()
        log.info("job %s (%s) completed", job_id, job.engine_id)
    except Exception as exc:
        session.rollback()
        # The DB rows were rolled back; remove the bytes those artifacts already wrote.
        for art in ctx.created if ctx else []:
            try:
                await get_storage(art.connection_id).delete(art.object_key)
            except Exception:
                log.warning("could not clean up object %s", art.object_key)
        job = session.get(ProcessingJob, job_id)
        permanent = isinstance(exc, EngineError)
        if permanent or job.attempts >= job.max_attempts:
            job.status, job.finished_at = "failed", utcnow()
        else:
            job.status = "pending"
        job.error = str(exc) if permanent else f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=5)}"
        session.commit()
        log.warning("job %s (%s) %s: %s", job_id, job.engine_id, job.status, exc)
    finally:
        session.close()


def recover_interrupted() -> int:
    """Jobs left 'running' by a crashed worker go back to pending. Call only when no other worker is live."""
    with SessionLocal() as s:
        n = s.execute(update(ProcessingJob).where(ProcessingJob.status == "running")
                      .values(status="pending")).rowcount
        s.commit()
        return n


class JobRunner:
    def __init__(self, concurrency: int = 2, poll_interval: float = 0.5):
        self.sem = asyncio.Semaphore(concurrency)
        self.poll_interval = poll_interval
        self._stop = asyncio.Event()
        self._tasks: set[asyncio.Task] = set()
        self._wake = asyncio.Event()

    def notify(self) -> None:
        self._wake.set()

    async def _tick(self) -> bool:
        await self.sem.acquire()
        with SessionLocal() as s:
            job_id = _claim_next(s)
        if job_id is None:
            self.sem.release()
            return False
        task = asyncio.create_task(run_job(job_id))
        self._tasks.add(task)
        task.add_done_callback(lambda t: (self._tasks.discard(t), self.sem.release(), self.notify()))
        return True

    async def run_forever(self) -> None:
        while not self._stop.is_set():
            try:
                if await self._tick():
                    continue
            except Exception:
                log.exception("job runner tick failed")
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=self.poll_interval)
            except TimeoutError:
                pass

    async def drain(self) -> None:
        """Run until nothing is runnable or in flight (tests, CLI batch mode)."""
        while True:
            claimed = await self._tick()
            if not claimed:
                if not self._tasks:
                    return
                await asyncio.wait(set(self._tasks), return_when=asyncio.FIRST_COMPLETED)

    async def stop(self) -> None:
        self._stop.set()
        self.notify()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
