from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Every field can be overridden with a PRODOC_* env var."""

    model_config = SettingsConfigDict(env_prefix="PRODOC_", env_file=".env", extra="ignore")

    # SQLite for local dev; set to postgresql+psycopg://... in deployment.
    database_url: str = "sqlite:///./data/prodoc.db"

    # Default storage connection: "local" or "s3" (S3 / MinIO / R2 ...).
    storage_backend: str = "local"
    local_storage_root: Path = Path("./data/objects")
    s3_endpoint_url: str | None = None
    s3_bucket: str = "prodoc"
    s3_region: str | None = None
    s3_access_key: str | None = None
    s3_secret_key: str | None = None

    # Job runner
    worker_concurrency: int = 2
    run_worker_in_api: bool = True  # embedded worker for dev; disable when running separate workers

    max_upload_bytes: int = 500 * 1024 * 1024

    # Credential encryption (Fernet key). Unset → a dev key file is generated at secret_key_file.
    secret_key: str | None = None
    secret_key_file: Path = Path("./data/secret.key")

    # OCR rendering
    ocr_dpi: int = 200

    # Data infrastructure (Connections, API keys)
    # Comma-separated directories that "local" filesystem connections may point inside. Empty = disabled.
    local_connection_roots: str = ""
    # Allow URL imports / HTTP connections to private, loopback and link-local addresses (SSRF guard off).
    allow_private_urls: bool = False
    # Reject unauthenticated /api/v1 requests (everything except /health needs `Authorization: Bearer pdk_...`).
    require_api_key: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
