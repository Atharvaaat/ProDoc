"""Workflow definitions (the backend of ProDoc Studio): a DAG of engine nodes.

{"nodes": [{"id": "ocr", "engine": "ocr"},
           {"id": "pii", "engine": "pii", "depends_on": ["ocr"], "config": {...}, "provider": null}]}
"""

from graphlib import CycleError, TopologicalSorter
from typing import Any

from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from prodoc.core.ids import new_id
from prodoc.engines.registry import get_engine
from prodoc.models import Document, ProcessingJob, Workflow, WorkflowExecution
from prodoc.orchestration.jobs import enqueue


class WorkflowNode(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    engine: str
    provider: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)


class WorkflowDefinition(BaseModel):
    nodes: list[WorkflowNode] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self):
        ids = [n.id for n in self.nodes]
        if len(ids) != len(set(ids)):
            raise ValueError("node ids must be unique")
        for n in self.nodes:
            get_engine(n.engine)  # raises EngineError for unknown engines
            missing = set(n.depends_on) - set(ids)
            if missing:
                raise ValueError(f"node {n.id!r} depends on unknown node(s) {sorted(missing)}")
        try:
            tuple(TopologicalSorter({n.id: n.depends_on for n in self.nodes}).static_order())
        except CycleError as e:
            raise ValueError(f"workflow has a cycle: {e.args[1]}") from None
        return self

    def ordered(self) -> list[WorkflowNode]:
        by_id = {n.id: n for n in self.nodes}
        return [by_id[i] for i in TopologicalSorter({n.id: n.depends_on for n in self.nodes}).static_order()]


def execute(session: Session, workflow: Workflow, document: Document) -> WorkflowExecution:
    defn = WorkflowDefinition.model_validate(workflow.definition)
    ex = WorkflowExecution(id=new_id("exec"), workspace_id=workflow.workspace_id, workflow_id=workflow.id,
                           workflow_version=workflow.version, document_id=document.id,
                           definition=workflow.definition)
    session.add(ex)
    session.flush()
    job_ids: dict[str, str] = {}
    for node in defn.ordered():
        job = enqueue(session, document, node.engine, provider=node.provider, config=node.config,
                      depends_on=[job_ids[d] for d in node.depends_on],
                      workflow_execution_id=ex.id, node_id=node.id)
        job_ids[node.id] = job.id
    return ex


def execution_status(jobs: list[ProcessingJob]) -> str:
    statuses = {j.status for j in jobs}
    if "failed" in statuses:
        return "failed" if statuses <= {"failed", "completed"} else "running"
    if statuses == {"completed"}:
        return "completed"
    return "running" if statuses & {"running", "completed"} else "pending"


TEMPLATES: dict[str, dict[str, Any]] = {
    "secure_document": {
        "name": "Secure Document",
        "description": "OCR → PII detection → Redaction (plus classification).",
        "definition": {"nodes": [
            {"id": "ocr", "engine": "ocr"},
            {"id": "classify", "engine": "classify", "depends_on": ["ocr"]},
            {"id": "pii", "engine": "pii", "depends_on": ["ocr"]},
            {"id": "redact", "engine": "redact", "depends_on": ["pii", "classify"]},
        ]},
    },
    "document_intake": {
        "name": "Document Intake",
        "description": "OCR & extraction → Classification → PII scan (review before redaction).",
        "definition": {"nodes": [
            {"id": "ocr", "engine": "ocr"},
            {"id": "classify", "engine": "classify", "depends_on": ["ocr"]},
            {"id": "pii", "engine": "pii", "depends_on": ["classify"]},
        ]},
    },
}
