"""Credential vault (plan §18.1: never store plaintext secrets, never return them).
Fernet (AES-128-CBC + HMAC) with PRODOC_SECRET_KEY; in dev a key file is generated next to the DB.
Swap-in point for HashiCorp Vault / a cloud secret manager."""

import json
import logging
import os
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from prodoc.core.config import get_settings

log = logging.getLogger("prodoc.secrets")


@lru_cache
def _fernet() -> Fernet:
    s = get_settings()
    if s.secret_key:
        return Fernet(s.secret_key.encode())
    path = Path(s.secret_key_file)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(Fernet.generate_key())
        os.chmod(path, 0o600)
        log.warning("Generated a development secret key at %s — set PRODOC_SECRET_KEY in production.", path)
    return Fernet(path.read_bytes().strip())


def encrypt(secrets: dict[str, str]) -> str | None:
    return _fernet().encrypt(json.dumps(secrets).encode()).decode() if secrets else None


def decrypt(token: str | None) -> dict[str, str]:
    if not token:
        return {}
    try:
        return json.loads(_fernet().decrypt(token.encode()))
    except InvalidToken as e:
        raise RuntimeError("Stored credentials can't be decrypted — was PRODOC_SECRET_KEY changed?") from e
