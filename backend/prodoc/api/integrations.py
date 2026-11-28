"""Models & Providers: the OCR provider catalog and configured integrations (credentials encrypted,
never returned)."""

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update

from prodoc.api.deps import DB, WS, get_owned
from prodoc.core.db import utcnow
from prodoc.core.ids import new_id
from prodoc.core.secrets import decrypt, encrypt
from prodoc.models import Integration
from prodoc.ocr import service as ocr
from prodoc.ocr.base import OCRUnavailable
from prodoc.ocr.registry import PROVIDERS, catalog

router = APIRouter(prefix="/api/v1", tags=["integrations"])


class IntegrationIn(BaseModel):
    provider_type: str
    name: str = Field(min_length=1, max_length=255)
    settings: dict[str, Any] = Field(default_factory=dict)
    secrets: dict[str, str | None] | None = None  # omitted key = keep; null = remove
    enabled: bool = True
    is_default: bool = False


def _out(i: Integration) -> dict[str, Any]:
    return {"id": i.id, "provider_type": i.provider_type, "kind": i.kind, "name": i.name,
            "settings": i.settings or {}, "secrets_set": i.secrets_set or [], "enabled": i.enabled,
            "is_default": i.is_default, "last_test": i.last_test, "created_at": i.created_at,
            "updated_at": i.updated_at}


def _apply(session, integ: Integration, body: IntegrationIn) -> None:
    provider = PROVIDERS.get(body.provider_type)
    if provider is None:
        raise HTTPException(422, f"Unknown provider type '{body.provider_type}'")
    schema = provider.settings_schema
    secret_keys = {k for k, f in schema.items() if f.secret}
    unknown = set(body.settings) - (set(schema) - secret_keys)
    if unknown:
        raise HTTPException(422, f"Unknown or secret settings field(s) {sorted(unknown)} — secrets go in 'secrets'.")
    if body.secrets and set(body.secrets) - secret_keys:
        raise HTTPException(422, f"Unknown secret field(s) {sorted(set(body.secrets) - secret_keys)}")
    secrets = decrypt(integ.secrets_ciphertext) if integ.provider_type == body.provider_type else {}
    for k, v in (body.secrets or {}).items():
        if v is None or v == "":
            secrets.pop(k, None)
        else:
            secrets[k] = v
    try:
        provider.resolve_settings(body.settings, secrets)  # required-field check
    except OCRUnavailable as e:
        raise HTTPException(422, str(e)) from None
    integ.provider_type, integ.name, integ.settings = body.provider_type, body.name, body.settings
    integ.secrets_ciphertext, integ.secrets_set = encrypt(secrets), sorted(secrets)
    integ.enabled, integ.is_default = body.enabled, body.is_default and body.enabled
    if integ.is_default:  # one default OCR integration per workspace
        session.execute(update(Integration).where(
            Integration.workspace_id == integ.workspace_id, Integration.kind == "ocr",
            Integration.id != integ.id).values(is_default=False))


@router.get("/ocr/providers")
def ocr_providers():
    return catalog()


@router.get("/integrations")
def list_integrations(session: DB, ws: WS):
    q = select(Integration).where(Integration.workspace_id == ws.id).order_by(Integration.created_at)
    return [_out(i) for i in session.scalars(q)]


@router.post("/integrations", status_code=201)
def create_integration(body: IntegrationIn, session: DB, ws: WS):
    integ = Integration(id=new_id("int"), workspace_id=ws.id, kind="ocr", provider_type=body.provider_type,
                        name=body.name)
    session.add(integ)
    session.flush()
    _apply(session, integ, body)
    session.commit()
    return _out(integ)


@router.get("/integrations/{integration_id}")
def get_integration(integration_id: str, session: DB, ws: WS):
    return _out(get_owned(session, Integration, integration_id, ws, "integration"))


@router.put("/integrations/{integration_id}")
def update_integration(integration_id: str, body: IntegrationIn, session: DB, ws: WS):
    integ = get_owned(session, Integration, integration_id, ws, "integration")
    _apply(session, integ, body)
    integ.last_test = None
    session.commit()
    return _out(integ)


@router.delete("/integrations/{integration_id}", status_code=204)
def delete_integration(integration_id: str, session: DB, ws: WS):
    session.delete(get_owned(session, Integration, integration_id, ws, "integration"))
    session.commit()


@router.post("/integrations/{integration_id}/test")
async def test_integration(integration_id: str, session: DB, ws: WS):
    integ = get_owned(session, Integration, integration_id, ws, "integration")
    try:
        result = await ocr.test_resolved(ocr.from_integration(integ))
    except OCRUnavailable as e:
        result = {"ok": False, "message": str(e), "sample_text": "", "latency_ms": 0}
    integ.last_test = {**result, "at": utcnow().isoformat()}
    session.commit()
    return result
