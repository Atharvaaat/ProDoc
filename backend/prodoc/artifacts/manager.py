"""Artifact Manager (plan §18.3): every output is an independently addressable, versioned artifact.
Metadata lives in our DB; bytes live in whichever storage connection holds them."""

import mimetypes
from pathlib import PurePosixPath
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from prodoc.core.hashing import sha256
from prodoc.core.ids import new_id
from prodoc.models import Artifact, ArtifactDependency, Document
from prodoc.storage import get_storage


class ArtifactManager:
    def __init__(self, session: Session):
        self.session = session

    async def create(self, document: Document, path: str, data: bytes, artifact_type: str, *,
                     job_id: str | None = None, engine_id: str | None = None,
                     engine_version: str | None = None, metadata: dict[str, Any] | None = None,
                     depends_on: list[str] | None = None, content_type: str | None = None,
                     connection_id: str = "default") -> Artifact:
        p = PurePosixPath(path)
        if p.is_absolute() or ".." in p.parts:
            raise ValueError(f"invalid artifact path: {path!r}")
        version = (self.session.scalar(
            select(func.max(Artifact.version)).where(
                Artifact.document_id == document.id, Artifact.path == path)
        ) or 0) + 1
        ctype = content_type or mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        artifact_id = new_id("art")
        key = f"{document.workspace_id}/{document.id}/{artifact_id}/{path}"  # never overwrites
        await get_storage(connection_id).upload(data, key, ctype, {"artifact_id": artifact_id})
        art = Artifact(
            id=artifact_id, workspace_id=document.workspace_id, document_id=document.id, job_id=job_id,
            artifact_type=artifact_type, path=path, format=p.suffix.lstrip(".") or "bin",
            content_type=ctype, version=version, connection_id=connection_id, object_key=key,
            size_bytes=len(data), checksum=sha256(data), engine_id=engine_id,
            engine_version=engine_version, metadata_=metadata or {},
        )
        self.session.add(art)
        self.session.flush()
        for dep in depends_on or []:
            self.session.add(ArtifactDependency(artifact_id=art.id, depends_on_id=dep))
        return art

    def latest(self, document_id: str, artifact_type: str) -> Artifact | None:
        return self.session.scalars(
            select(Artifact).where(Artifact.document_id == document_id, Artifact.artifact_type == artifact_type)
            .order_by(Artifact.created_at.desc(), Artifact.version.desc()).limit(1)
        ).first()

    @staticmethod
    async def read(artifact: Artifact) -> bytes:
        return await get_storage(artifact.connection_id).download(artifact.object_key)

    async def delete(self, artifact: Artifact) -> None:
        await get_storage(artifact.connection_id).delete(artifact.object_key)
        self.session.delete(artifact)
