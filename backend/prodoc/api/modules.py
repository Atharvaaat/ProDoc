"""Module summaries for the module landing pages (OCR, PII, Translation, Vision, Media, Conversion)."""

import json
from collections import Counter
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from prodoc.api.deps import DB, WS
from prodoc.artifacts.manager import ArtifactManager
from prodoc.models import Artifact, Document, ProcessingJob
from prodoc.schemas.api import JobOut

router = APIRouter(prefix="/api/v1/modules", tags=["modules"])

MODULES: dict[str, list[str]] = {
    "ocr": ["ocr"],
    "pii": ["pii", "redact"],
    "translation": ["translate"],
    "vision": ["vision"],
    "media": ["media"],
    "conversion": ["convert"],
}
PII_REPORT_CAP = 200  # documents whose latest pii_report is read from storage
OCR_JOB_CAP = 5000


def _counts(session, ws_id: str, engines: list[str]) -> dict[str, Any]:
    jobs = dict.fromkeys(["pending", "running", "completed", "failed"], 0)
    for status, n in session.execute(
            select(ProcessingJob.status, func.count()).where(
                ProcessingJob.workspace_id == ws_id, ProcessingJob.engine_id.in_(engines))
            .group_by(ProcessingJob.status)):
        jobs[status] = n

    def distinct_docs(statuses):
        sub = (select(ProcessingJob.document_id).where(
            ProcessingJob.workspace_id == ws_id, ProcessingJob.engine_id.in_(engines),
            ProcessingJob.status.in_(statuses)).distinct().subquery())
        return session.scalar(select(func.count()).select_from(sub)) or 0

    # Only documents the module's engines can process (e.g. media → audio/video) count toward the module.
    from prodoc.engines.registry import all_engines

    kinds = {k for e in all_engines() if e.info.engine_id in engines for k in e.info.input_types}
    q = select(func.count()).select_from(Document).where(Document.workspace_id == ws_id)
    if kinds and "*" not in kinds:
        q = q.where(Document.kind.in_(kinds))
    total = session.scalar(q) or 0
    processed = distinct_docs(["completed"])
    return {"documents_total": total, "documents_processed": processed,
            "documents_pending": distinct_docs(["pending", "running"]),
            "documents_unprocessed": max(total - processed, 0), "jobs": jobs}


async def _pii_extra(session, ws_id: str) -> dict[str, Any]:
    reports = session.scalars(
        select(Artifact).where(Artifact.workspace_id == ws_id, Artifact.artifact_type == "pii_report")
        .order_by(Artifact.created_at.desc(), Artifact.version.desc()).limit(PII_REPORT_CAP * 5))
    latest: dict[str, Artifact] = {}
    for a in reports:
        if a.document_id not in latest:
            latest[a.document_id] = a
            if len(latest) >= PII_REPORT_CAP:
                break
    by_type: Counter = Counter()
    with_pii = 0
    for art in latest.values():
        try:
            rep = json.loads(await ArtifactManager.read(art))
        except Exception:  # missing / unreadable object: skip, don't fail the page
            continue
        counts = rep.get("counts_by_type") or {}
        by_type.update({k: int(v) for k, v in counts.items()})
        if rep.get("entity_count", sum(counts.values())):
            with_pii += 1
    redacted = session.scalar(
        select(func.count(func.distinct(Artifact.document_id))).where(
            Artifact.workspace_id == ws_id, Artifact.artifact_type == "redacted_document")) or 0
    return {"entities_by_type": dict(by_type.most_common()), "documents_with_pii": with_pii,
            "redacted_documents": redacted, "documents_scanned": len(latest),
            "truncated": len(latest) >= PII_REPORT_CAP}


def _ocr_extra(session, ws_id: str) -> dict[str, Any]:
    pages_total = session.scalar(select(func.coalesce(func.sum(Document.page_count), 0))
                                 .where(Document.workspace_id == ws_id)) or 0
    jobs = session.execute(
        select(ProcessingJob.document_id, ProcessingJob.result).where(
            ProcessingJob.workspace_id == ws_id, ProcessingJob.engine_id == "ocr",
            ProcessingJob.status == "completed")
        .order_by(ProcessingJob.finished_at.desc()).limit(OCR_JOB_CAP))
    providers: Counter = Counter()
    pages_ocred: dict[str, int] = {}
    for doc_id, result in jobs:
        ocr = (result or {}).get("ocr") or {}
        providers[ocr.get("provider_type") or "native"] += 1
        if doc_id not in pages_ocred:  # latest run per document
            pages_ocred[doc_id] = len(ocr.get("pages_ocred") or [])
    return {"pages_total": int(pages_total), "pages_ocred": sum(pages_ocred.values()),
            "providers_used": dict(providers.most_common())}


def _check(module: str) -> list[str]:
    if module not in MODULES:
        raise HTTPException(404, f"Unknown module '{module}'. Known: {', '.join(MODULES)}")
    return MODULES[module]


@router.get("")
def list_modules(session: DB, ws: WS):
    return [{"module": m, "engine_ids": e, **_counts(session, ws.id, e)} for m, e in MODULES.items()]


@router.get("/{module}")
async def module_summary(module: str, session: DB, ws: WS):
    engines = _check(module)
    recent = session.scalars(
        select(ProcessingJob).where(ProcessingJob.workspace_id == ws.id, ProcessingJob.engine_id.in_(engines))
        .order_by(ProcessingJob.created_at.desc()).limit(10))
    extra: dict[str, Any] = {}
    if module == "pii":
        extra = await _pii_extra(session, ws.id)
    elif module == "ocr":
        extra = _ocr_extra(session, ws.id)
    return {"module": module, "engine_ids": engines, **_counts(session, ws.id, engines),
            "recent_jobs": [JobOut.model_validate(j) for j in recent], "extra": extra}
