"""Connection providers (plan §16/§19): catalog with settings schemas, and connector construction
from a stored DataConnection (secrets decrypted only here, at call time)."""

from dataclasses import dataclass, field
from importlib.util import find_spec
from typing import Any

from prodoc.connectors.base import ConnectorError, DataConnector, RemoteObject  # noqa: F401
from prodoc.core.secrets import decrypt
from prodoc.ocr.base import SettingField

F = SettingField


@dataclass
class ConnectionProvider:
    type: str
    name: str
    connection_type: str
    description: str
    settings_schema: dict[str, SettingField]
    python_packages: list[str] = field(default_factory=list)
    install_hint: str | None = None
    can_browse: bool = True

    def installed(self) -> bool:
        try:
            return all(find_spec(p) is not None for p in self.python_packages)
        except ValueError:  # module present in sys.modules without a spec
            return True

    def describe(self) -> dict[str, Any]:
        ok = self.installed()
        return {"type": self.type, "name": self.name, "connection_type": self.connection_type,
                "description": self.description, "installed": ok,
                "install_hint": None if ok else self.install_hint, "can_browse": self.can_browse,
                "settings_schema": {k: v.model_dump(exclude_none=True) for k, v in self.settings_schema.items()}}

    def resolve(self, settings: dict[str, Any], secrets: dict[str, str]) -> dict[str, Any]:
        out = {}
        for key, f in self.settings_schema.items():
            val = (secrets if f.secret else settings).get(key, f.default)
            if f.required and val in (None, ""):
                raise ConnectorError(f"{self.name}: '{f.label}' is required.")
            out[key] = val
        return out


def _s3_schema(endpoint_required: bool, endpoint_hint: str, region_default: str | None = None):
    return {
        "endpoint_url": F(label="Endpoint URL", description=endpoint_hint, required=endpoint_required),
        "bucket": F(label="Bucket", required=True),
        "region": F(label="Region", default=region_default),
        "prefix": F(label="Prefix", description="Only objects under this key prefix are visible."),
        "access_key_id": F(label="Access key ID", secret=True,
                           description="Leave empty to use the server's ambient credentials."),
        "secret_access_key": F(label="Secret access key", secret=True),
    }


_S3_HINT = "pip install 'prodoc[s3]' (boto3)"
PROVIDERS: dict[str, ConnectionProvider] = {p.type: p for p in (
    ConnectionProvider("s3", "Amazon S3", "object_storage", "AWS S3 buckets.",
                       _s3_schema(False, "Leave empty for AWS."), ["boto3"], _S3_HINT),
    ConnectionProvider("minio", "MinIO", "object_storage", "Self-hosted S3-compatible object storage.",
                       _s3_schema(True, "e.g. https://minio.example.com"), ["boto3"], _S3_HINT),
    ConnectionProvider("r2", "Cloudflare R2", "object_storage", "S3-compatible R2 buckets.",
                       _s3_schema(True, "https://<account_id>.r2.cloudflarestorage.com", "auto"), ["boto3"],
                       _S3_HINT),
    ConnectionProvider("b2", "Backblaze B2", "object_storage", "B2 via its S3-compatible API.",
                       _s3_schema(True, "e.g. https://s3.us-west-004.backblazeb2.com"), ["boto3"], _S3_HINT),
    ConnectionProvider("local", "Local filesystem", "filesystem",
                       "A server directory inside PRODOC_LOCAL_CONNECTION_ROOTS (development / private deployments).",
                       {"root": F(label="Root directory", required=True,
                                  description="Absolute path inside one of PRODOC_LOCAL_CONNECTION_ROOTS.")}),
    ConnectionProvider("sftp", "SFTP", "filesystem", "SFTP server (stub — not implemented yet).", {
        "host": F(label="Host", required=True),
        "port": F(type="integer", label="Port", default=22),
        "username": F(label="Username", required=True),
        "root": F(label="Remote directory", default="/"),
        "password": F(label="Password", secret=True),
        "private_key": F(label="Private key (PEM)", secret=True),
    }, ["paramiko"], "pip install paramiko"),
    ConnectionProvider("http", "HTTP(S)", "http",
                       "Import files by URL. Private and loopback addresses are blocked.", {
                           "base_url": F(label="Base URL", description="Optional; import keys are joined to it."),
                           "authorization": F(label="Authorization header", secret=True,
                                              description="Sent only to the base URL's origin, e.g. 'Bearer …'."),
                       }, can_browse=False),
)}


def catalog() -> list[dict[str, Any]]:
    return [p.describe() for p in PROVIDERS.values()]


def get_provider(provider: str) -> ConnectionProvider:
    try:
        return PROVIDERS[provider]
    except KeyError:
        raise ConnectorError(f"Unknown connection provider '{provider}'. Known: {', '.join(PROVIDERS)}") from None


def build(provider: str, settings: dict[str, Any], secrets: dict[str, str]) -> DataConnector:
    cfg = get_provider(provider).resolve(settings, secrets)
    if provider in ("s3", "minio", "r2", "b2"):
        from prodoc.connectors.s3 import S3Connector

        return S3Connector(provider, **cfg)
    if provider == "local":
        from prodoc.connectors.local import LocalFolderConnector

        return LocalFolderConnector(cfg["root"])
    if provider == "http":
        from prodoc.connectors.http import HttpConnector

        return HttpConnector(**cfg)
    if provider == "sftp":
        from prodoc.connectors.sftp import SftpConnector

        return SftpConnector(**cfg)
    raise ConnectorError(f"Unknown connection provider '{provider}'")


def for_connection(conn) -> DataConnector:
    return build(conn.provider, conn.settings or {}, decrypt(conn.secrets_ciphertext))
