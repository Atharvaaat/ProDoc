"""Processing engine contract (plan §6). Engines are stateless: a job's result lives on the job
row and in artifacts, so `get_result()` from the plan's sketch is served by the Jobs API instead."""

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from prodoc.artifacts.manager import ArtifactManager
from prodoc.models import Artifact, Document
from prodoc.schemas.document_model import DocumentModel, ProcessingRecord
from prodoc.storage import get_storage


class EngineInfo(BaseModel):
    """Registry entry: lets the frontend render operations dynamically instead of hardcoding them."""

    engine_id: str
    name: str
    version: str
    description: str = ""
    input_types: list[str]
    output_types: list[str]
    capabilities: list[str]
    providers: list[dict[str, Any]] = Field(default_factory=list)
    default_provider: str | None = None
    requires: list[str] = Field(default_factory=list)  # engine ids whose output this engine consumes
    config_schema: dict[str, Any] = Field(default_factory=dict)
    configurable: bool = True


class EngineError(Exception):
    """Expected, user-facing failure (bad input, missing prerequisite). Not retried."""


class Provider(ABC):
    """One implementation behind an engine (e.g. OCR → native, tesseract, doctr, Mistral OCR)."""

    name: str
    description: str = ""

    def is_available(self) -> bool:
        return True


@dataclass
class EngineResult:
    summary: dict[str, Any] = field(default_factory=dict)
    artifact_ids: list[str] = field(default_factory=list)


class JobContext:
    """What an engine gets to work with: the document, its originals, prior artifacts, and a way to
    publish new artifacts. Engines never touch the DB or storage backends directly."""

    def __init__(self, session: Session, document: Document, job_id: str | None,
                 engine: "ProcessingEngine", provider: str | None, config: dict[str, Any]):
        self.session = session
        self.document = document
        self.job_id = job_id
        self.engine = engine
        self.provider = provider
        self.config = config
        self.artifacts = ArtifactManager(session)
        self.created: list[Artifact] = []

    async def read_original(self) -> bytes:
        return await get_storage(self.document.connection_id).download(self.document.object_key)

    def latest_artifact(self, artifact_type: str) -> Artifact | None:
        return self.artifacts.latest(self.document.id, artifact_type)

    async def load_document_model(self) -> tuple[DocumentModel, Artifact]:
        art = self.latest_artifact("document_model")
        if art is None:
            raise EngineError("No document model for this document yet — run the 'ocr' engine first.")
        return DocumentModel.model_validate_json(await ArtifactManager.read(art)), art

    async def save(self, path: str, data: bytes | str | dict | list, artifact_type: str, *,
                   metadata: dict[str, Any] | None = None, depends_on: list[str] | None = None,
                   content_type: str | None = None) -> Artifact:
        if isinstance(data, (dict, list)):
            data = json.dumps(data, ensure_ascii=False, indent=2)
            content_type = content_type or "application/json"
        if isinstance(data, str):
            data = data.encode()
        art = await self.artifacts.create(
            self.document, path, data, artifact_type, job_id=self.job_id,
            engine_id=self.engine.info.engine_id, engine_version=self.engine.info.version,
            metadata=metadata, depends_on=depends_on, content_type=content_type,
        )
        self.created.append(art)
        return art

    async def save_document_model(self, model: DocumentModel, depends_on: list[str] | None = None) -> Artifact:
        model.processing.append(ProcessingRecord(
            engine_id=self.engine.info.engine_id, engine_version=self.engine.info.version,
            provider=self.provider or "", job_id=self.job_id, config=self.config,
        ))
        return await self.save("extracted/document.json", model.model_dump(mode="json"),
                               "document_model", depends_on=depends_on)


class ProcessingEngine(ABC):
    info: EngineInfo
    providers: dict[str, Provider] = {}

    def get_capabilities(self) -> EngineInfo:
        info = self.info.model_copy()
        info.providers = [
            {"name": p.name, "description": p.description, "available": p.is_available()}
            for p in self.providers.values()
        ]
        return info

    def validate_input(self, document: Document) -> None:
        if "*" not in self.info.input_types and document.kind not in self.info.input_types:
            raise EngineError(
                f"Engine '{self.info.engine_id}' does not accept '{document.kind}' input "
                f"(accepts: {', '.join(self.info.input_types)})."
            )

    def resolve_provider(self, requested: str | None) -> str | None:
        if not self.providers:
            return None
        name = requested or self.info.default_provider
        if name not in self.providers:
            raise EngineError(f"Unknown provider '{name}' for engine '{self.info.engine_id}'. "
                              f"Available: {', '.join(self.providers)}.")
        if not self.providers[name].is_available():
            raise EngineError(f"Provider '{name}' is not installed/available on this deployment.")
        return name

    @abstractmethod
    async def process(self, ctx: JobContext) -> EngineResult: ...
