from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class DocumentOut(_ORM):
    id: str
    filename: str
    content_type: str
    kind: str
    size_bytes: int
    checksum: str
    page_count: int | None
    doc_type: str | None
    metadata: dict[str, Any] = Field(validation_alias="metadata_")
    created_at: datetime
    duplicate: bool | None = None
    execution_id: str | None = None


class Page_(BaseModel):
    items: list
    total: int


class ArtifactOut(_ORM):
    id: str
    document_id: str
    job_id: str | None
    artifact_type: str
    path: str
    format: str
    content_type: str
    version: int
    size_bytes: int
    checksum: str
    engine_id: str | None
    engine_version: str | None
    metadata: dict[str, Any] = Field(validation_alias="metadata_")
    created_at: datetime
    download_url: str = ""


class JobOut(_ORM):
    id: str
    document_id: str
    engine_id: str
    engine_version: str | None
    provider: str | None
    config: dict[str, Any]
    status: str
    depends_on: list[str]
    attempts: int
    max_attempts: int
    error: str | None
    result: dict[str, Any] | None
    workflow_execution_id: str | None
    node_id: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class ProcessRequest(BaseModel):
    document_id: str
    provider: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)


class WorkflowIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str = ""
    definition: dict[str, Any]


class WorkflowOut(_ORM):
    id: str
    name: str
    description: str
    definition: dict[str, Any]
    version: int
    created_at: datetime
    updated_at: datetime


class ExecuteRequest(BaseModel):
    document_ids: list[str] = Field(min_length=1, max_length=1000)


class ExecutionOut(BaseModel):
    id: str
    workflow_id: str
    workflow_version: int
    document_id: str
    status: str
    jobs: list[JobOut]
    created_at: datetime
