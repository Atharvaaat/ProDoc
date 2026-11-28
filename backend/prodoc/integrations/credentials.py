"""Shared credential resolution for every engine that calls an external model/service.

Any engine (OCR, translation, vision, transcription, ...) can accept an integration id as its
`provider` and get back the provider type plus settings merged with decrypted secrets. Secrets are
decrypted only here, at call time, and must never be logged, stored in results, or returned by APIs.
"""

from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from prodoc.core.secrets import decrypt
from prodoc.models import Integration


class IntegrationError(Exception):
    """Missing/disabled/foreign integration — permanent, user-facing."""


@dataclass
class ResolvedIntegration:
    id: str
    name: str
    provider_type: str          # e.g. "anthropic", "openai_compatible", "google_vision", ...
    settings: dict[str, Any]    # non-secret settings merged with decrypted secrets

    def get(self, key: str, default: Any = None) -> Any:
        v = self.settings.get(key)
        return default if v in (None, "") else v


def resolve_integration(session: Session, workspace_id: str, integration_id: str,
                        allowed_types: set[str] | None = None) -> ResolvedIntegration:
    integ = session.get(Integration, integration_id)
    if integ is None or integ.workspace_id != workspace_id:
        raise IntegrationError(f"Integration {integration_id} not found.")
    if not integ.enabled:
        raise IntegrationError(f"Integration '{integ.name}' is disabled.")
    if allowed_types and integ.provider_type not in allowed_types:
        raise IntegrationError(f"Integration '{integ.name}' is a {integ.provider_type} integration; "
                               f"this engine needs one of: {', '.join(sorted(allowed_types))}.")
    # Apply the provider's declared defaults when it's a known OCR/VLM provider type.
    from prodoc.ocr.registry import PROVIDERS

    secrets = decrypt(integ.secrets_ciphertext)
    p = PROVIDERS.get(integ.provider_type)
    if p is not None:
        merged = {k: (secrets if f.secret else (integ.settings or {})).get(k, f.default)
                  for k, f in p.settings_schema.items()}
    else:
        merged = {**(integ.settings or {}), **secrets}
    return ResolvedIntegration(integ.id, integ.name, integ.provider_type, merged)
