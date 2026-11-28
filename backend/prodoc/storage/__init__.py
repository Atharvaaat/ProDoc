"""Storage connections. For now one configured default connection; the Connection Manager
(plan §16/§18.1) will register many and route by storage policy."""

from functools import lru_cache

from prodoc.core.config import get_settings
from prodoc.storage.base import ObjectNotFound, ObjectStorageConnector  # noqa: F401


@lru_cache
def get_storage(connection_id: str = "default") -> ObjectStorageConnector:
    if connection_id != "default":
        raise KeyError(f"unknown storage connection: {connection_id}")
    s = get_settings()
    if s.storage_backend == "local":
        from prodoc.storage.local import LocalStorageConnector

        return LocalStorageConnector(s.local_storage_root)
    if s.storage_backend == "s3":
        from prodoc.storage.s3 import S3StorageConnector

        return S3StorageConnector(s.s3_bucket, s.s3_endpoint_url, s.s3_region, s.s3_access_key, s.s3_secret_key)
    raise ValueError(f"unsupported storage backend: {s.storage_backend}")
