"""API keys (plan §5, §22). The secret `pdk_...` is returned once at creation; only its SHA-256 hash and
first 8 characters are stored. Authentication itself lives in deps.authenticate."""

import secrets
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from prodoc.api.deps import API_KEY_PREFIX, DB, WS, get_owned, hash_api_key
from prodoc.core.db import utcnow
from prodoc.core.ids import new_id
from prodoc.models import ApiKey

router = APIRouter(prefix="/api/v1/api-keys", tags=["api-keys"])


class ApiKeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    scopes: list[str] = Field(default_factory=lambda: ["*"], max_length=50)


def _out(k: ApiKey) -> dict[str, Any]:
    return {"id": k.id, "name": k.name, "prefix": k.prefix, "scopes": k.scopes or ["*"],
            "created_at": k.created_at, "last_used_at": k.last_used_at, "revoked_at": k.revoked_at,
            "active": k.revoked_at is None}


@router.get("")
def list_keys(session: DB, ws: WS):
    q = select(ApiKey).where(ApiKey.workspace_id == ws.id).order_by(ApiKey.created_at.desc())
    return [_out(k) for k in session.scalars(q)]


@router.post("", status_code=201)
def create_key(body: ApiKeyIn, session: DB, ws: WS):
    secret = API_KEY_PREFIX + secrets.token_urlsafe(32)
    key = ApiKey(id=new_id("key"), workspace_id=ws.id, name=body.name, prefix=secret[:8],
                 key_hash=hash_api_key(secret), scopes=body.scopes or ["*"])
    session.add(key)
    session.commit()
    return {**_out(key), "secret": secret}


@router.delete("/{key_id}", status_code=204)
def revoke_key(key_id: str, session: DB, ws: WS):
    key = get_owned(session, ApiKey, key_id, ws, "API key")
    if key.revoked_at is None:
        key.revoked_at = utcnow()
        session.commit()
