"""Request-scoped dependencies. Workspace comes from a header for now; in deployment APISIX +
Keycloak (plan §5) authenticate the caller and inject the workspace claim."""

from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from prodoc.core.db import get_session
from prodoc.models import Workspace

DB = Annotated[Session, Depends(get_session)]


API_KEY_PREFIX = "pdk_"
_LAST_USED_THROTTLE_S = 60


def hash_api_key(secret: str) -> str:
    import hashlib

    return hashlib.sha256(secret.encode()).hexdigest()


def authenticate(request: Request, session: DB,
                 authorization: Annotated[str | None, Header()] = None):
    """App-wide dependency. `Authorization: Bearer pdk_...` → that ApiKey (401 if invalid/revoked).
    No key → None, unless PRODOC_REQUIRE_API_KEY is set and the path is under /api/."""
    import hmac
    from datetime import timedelta, timezone

    from prodoc.core.config import get_settings
    from prodoc.core.db import utcnow
    from prodoc.models import ApiKey

    if not request.url.path.startswith("/api/"):
        return None
    token = None
    if authorization:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() == "bearer" and value.strip().startswith(API_KEY_PREFIX):
            token = value.strip()
    if token is None:
        if get_settings().require_api_key:
            raise HTTPException(401, "API key required", headers={"WWW-Authenticate": "Bearer"})
        return None
    digest = hash_api_key(token)
    match = None
    for key in session.scalars(select(ApiKey).where(ApiKey.prefix == token[:8])):
        if hmac.compare_digest(key.key_hash, digest):
            match = key
    if match is None or match.revoked_at is not None:
        raise HTTPException(401, "Invalid or revoked API key", headers={"WWW-Authenticate": "Bearer"})
    now = utcnow()
    last = match.last_used_at
    if last is not None and last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    if last is None or now - last > timedelta(seconds=_LAST_USED_THROTTLE_S):
        match.last_used_at = now
        session.commit()
    return match


def current_workspace(session: DB, key: Annotated[object, Depends(authenticate)],
                      x_workspace_id: Annotated[str | None, Header()] = None) -> Workspace:
    if key is not None:
        if x_workspace_id is not None and x_workspace_id.strip() != key.workspace_id:
            raise HTTPException(403, "X-Workspace-Id does not match the API key's workspace")
        return session.get(Workspace, key.workspace_id)
    ws_id = (x_workspace_id or "default").strip()
    if not ws_id.replace("-", "").replace("_", "").isalnum() or len(ws_id) > 64:
        raise HTTPException(400, "invalid X-Workspace-Id")
    ws = session.get(Workspace, ws_id)
    if ws is None:
        ws = Workspace(id=ws_id, name=ws_id)
        session.add(ws)
        session.commit()
    return ws


WS = Annotated[Workspace, Depends(current_workspace)]


def get_owned(session: Session, model, obj_id: str, ws: Workspace, label: str):
    obj = session.get(model, obj_id)
    if obj is None or obj.workspace_id != ws.id:  # tenant isolation: never leak other workspaces' ids
        raise HTTPException(404, f"{label} not found")
    return obj


def artifact_out(a):
    from prodoc.schemas.api import ArtifactOut

    out = ArtifactOut.model_validate(a)
    out.download_url = f"/api/v1/artifacts/{a.id}/download"
    return out
