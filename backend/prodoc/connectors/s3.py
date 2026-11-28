"""S3-compatible connector: AWS S3, MinIO, Cloudflare R2, Backblaze B2 (via endpoint_url).
Keys are presented relative to the connection's `prefix`; reads can't leave it."""

import asyncio
from pathlib import PurePosixPath

from prodoc.connectors.base import ConnectorError, DataConnector, RemoteObject


class S3Connector(DataConnector):
    def __init__(self, provider: str, bucket: str, endpoint_url: str | None = None, region: str | None = None,
                 prefix: str | None = None, access_key_id: str | None = None,
                 secret_access_key: str | None = None):
        try:
            import boto3  # lazy: optional dependency
        except ImportError:
            raise ConnectorError("S3 connections need boto3 — pip install 'prodoc[s3]'.") from None
        self.provider = provider
        self.bucket = bucket
        self.prefix = (prefix or "").lstrip("/")
        if self.prefix and not self.prefix.endswith("/"):
            self.prefix += "/"
        self.client = boto3.client("s3", endpoint_url=endpoint_url or None, region_name=region or None,
                                   aws_access_key_id=access_key_id or None,
                                   aws_secret_access_key=secret_access_key or None)

    def _full(self, key: str) -> str:
        if not key or ".." in PurePosixPath(key).parts:
            raise ConnectorError(f"invalid object key: {key!r}", 400)
        return self.prefix + key.lstrip("/")

    async def list_objects(self, prefix=None, limit=1000):
        full_prefix = self.prefix + (prefix or "").lstrip("/")

        def _list():
            out, token = [], None
            while True:
                kw = {"Bucket": self.bucket, "Prefix": full_prefix, "MaxKeys": min(1000, limit - len(out) + 1)}
                if token:
                    kw["ContinuationToken"] = token
                resp = self.client.list_objects_v2(**kw)
                for o in resp.get("Contents", []):
                    if o["Key"].endswith("/"):
                        continue  # folder placeholder
                    if len(out) >= limit:
                        return out, True
                    mod = o.get("LastModified")
                    out.append(RemoteObject(o["Key"][len(self.prefix):], o.get("Size"),
                                            mod.isoformat() if hasattr(mod, "isoformat") else mod))
                if not resp.get("IsTruncated"):
                    return out, False
                token = resp.get("NextContinuationToken")

        try:
            return await asyncio.to_thread(_list)
        except ConnectorError:
            raise
        except Exception as e:  # botocore errors
            raise ConnectorError(f"Listing failed: {e}") from e

    async def read(self, key, max_bytes):
        full = self._full(key)

        def _get():
            resp = self.client.get_object(Bucket=self.bucket, Key=full)
            size = resp.get("ContentLength")
            if size is not None and size > max_bytes:
                raise ConnectorError("File too large", 413)
            data = resp["Body"].read(max_bytes + 1)
            if len(data) > max_bytes:
                raise ConnectorError("File too large", 413)
            return data

        try:
            return await asyncio.to_thread(_get)
        except ConnectorError:
            raise
        except Exception as e:
            raise ConnectorError(f"Read failed for {key}: {e}") from e

    async def _check(self):
        await asyncio.to_thread(self.client.head_bucket, Bucket=self.bucket)
        return f"Bucket '{self.bucket}' is reachable"
