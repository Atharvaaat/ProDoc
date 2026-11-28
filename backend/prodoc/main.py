import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select

from prodoc import __version__
from prodoc.api import artifacts, documents, integrations, jobs, processing, workflows
from prodoc.api import apikeys, collections, connections, modules, storage as storage_api
from prodoc.api.deps import DB, WS, authenticate
from prodoc.core.config import get_settings
from prodoc.core.db import init_db
from prodoc.models import Document, ProcessingJob, Workflow
from prodoc.orchestration.jobs import JobRunner, recover_interrupted

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    settings = get_settings()
    runner, task = None, None
    if settings.run_worker_in_api:
        recover_interrupted()
        runner = JobRunner(settings.worker_concurrency)
        task = asyncio.create_task(runner.run_forever())
    app.state.notify_runner = runner.notify if runner else (lambda: None)
    yield
    if runner:
        await runner.stop()
        task.cancel()


def create_app() -> FastAPI:
    app = FastAPI(title="ProDoc API", version=__version__, lifespan=lifespan,
                  description="Every format. Every insight. One platform.",
                  dependencies=[Depends(authenticate)])  # API keys (Bearer pdk_...) / PRODOC_REQUIRE_API_KEY
    app.state.notify_runner = lambda: None
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
                       allow_methods=["*"], allow_headers=["*"])
    # Data-infrastructure routers first: their static paths (/artifacts/search, /documents/import-url)
    # must win over the /{id} routes of the core routers.
    for r in (storage_api.router, connections.router, collections.router, apikeys.router, modules.router):
        app.include_router(r)
    for r in (documents.router, processing.router, jobs.router, artifacts.router, workflows.router,
              integrations.router):
        app.include_router(r)

    @app.get("/health", tags=["platform"])
    def health():
        return {"status": "ok", "version": __version__}

    @app.get("/api/v1/stats", tags=["platform"])
    def stats(session: DB, ws: WS):
        count = lambda q: session.scalar(select(func.count()).select_from(q.subquery()))  # noqa: E731
        processed = select(ProcessingJob.document_id).where(
            ProcessingJob.workspace_id == ws.id, ProcessingJob.status == "completed").distinct()
        return {
            "documents": count(select(Document.id).where(Document.workspace_id == ws.id)),
            "processed": count(processed),
            "running_jobs": count(select(ProcessingJob.id).where(
                ProcessingJob.workspace_id == ws.id, ProcessingJob.status.in_(["pending", "running"]))),
            "workflows": count(select(Workflow.id).where(Workflow.workspace_id == ws.id)),
        }

    return app


app = create_app()
