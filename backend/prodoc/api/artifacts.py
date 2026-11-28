from fastapi import APIRouter, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from prodoc.api.deps import DB, WS, artifact_out, get_owned
from prodoc.artifacts.manager import ArtifactManager
from prodoc.models import Artifact, ArtifactDependency
from prodoc.schemas.api import ArtifactOut
from prodoc.storage import get_storage

router = APIRouter(prefix="/api/v1/artifacts", tags=["artifacts"])


@router.get("", response_model=list[ArtifactOut])
def list_artifacts(session: DB, ws: WS, document_id: str | None = None, job_id: str | None = None,
                   artifact_type: str | None = None):
    q = select(Artifact).where(Artifact.workspace_id == ws.id)
    if document_id:
        q = q.where(Artifact.document_id == document_id)
    if job_id:
        q = q.where(Artifact.job_id == job_id)
    if artifact_type:
        q = q.where(Artifact.artifact_type == artifact_type)
    return [artifact_out(a) for a in session.scalars(q.order_by(Artifact.created_at.desc()).limit(1000))]


@router.get("/{artifact_id}", response_model=ArtifactOut)
def get_artifact(artifact_id: str, session: DB, ws: WS):
    return artifact_out(get_owned(session, Artifact, artifact_id, ws, "artifact"))


@router.get("/{artifact_id}/download")
async def download(artifact_id: str, session: DB, ws: WS):
    art = get_owned(session, Artifact, artifact_id, ws, "artifact")
    url = await get_storage(art.connection_id).generate_signed_url(art.object_key, 900)
    if url:
        return RedirectResponse(url)
    data = await ArtifactManager.read(art)
    name = art.path.rsplit("/", 1)[-1]
    return Response(data, media_type=art.content_type,
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/{artifact_id}/versions", response_model=list[ArtifactOut])
def versions(artifact_id: str, session: DB, ws: WS):
    art = get_owned(session, Artifact, artifact_id, ws, "artifact")
    q = select(Artifact).where(Artifact.document_id == art.document_id, Artifact.path == art.path)
    return [artifact_out(a) for a in session.scalars(q.order_by(Artifact.version.desc()))]


@router.get("/{artifact_id}/dependencies")
def dependencies(artifact_id: str, session: DB, ws: WS):
    art = get_owned(session, Artifact, artifact_id, ws, "artifact")
    up = select(Artifact).join(ArtifactDependency, ArtifactDependency.depends_on_id == Artifact.id) \
        .where(ArtifactDependency.artifact_id == art.id)
    down = select(Artifact).join(ArtifactDependency, ArtifactDependency.artifact_id == Artifact.id) \
        .where(ArtifactDependency.depends_on_id == art.id)
    return {"depends_on": [artifact_out(a) for a in session.scalars(up)],
            "dependents": [artifact_out(a) for a in session.scalars(down)]}


@router.delete("/{artifact_id}", status_code=204)
async def delete_artifact(artifact_id: str, session: DB, ws: WS):
    art = get_owned(session, Artifact, artifact_id, ws, "artifact")
    await ArtifactManager(session).delete(art)
    session.commit()
