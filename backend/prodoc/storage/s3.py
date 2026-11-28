import asyncio

from prodoc.storage.base import ObjectInfo, ObjectNotFound, ObjectStorageConnector


class S3StorageConnector(ObjectStorageConnector):
    """S3-compatible adapter: AWS S3, MinIO, Cloudflare R2, Backblaze B2. Requires `pip install prodoc[s3]`."""

    provider = "s3"

    def __init__(self, bucket: str, endpoint_url: str | None = None, region: str | None = None,
                 access_key: str | None = None, secret_key: str | None = None):
        import boto3  # lazy: optional dependency

        self.bucket = bucket
        self.client = boto3.client(
            "s3", endpoint_url=endpoint_url, region_name=region,
            aws_access_key_id=access_key, aws_secret_access_key=secret_key,
        )

    async def upload(self, data, key, content_type=None, metadata=None):
        kwargs = {"Bucket": self.bucket, "Key": key, "Body": data, "Metadata": metadata or {}}
        if content_type:
            kwargs["ContentType"] = content_type
        await asyncio.to_thread(self.client.put_object, **kwargs)
        return ObjectInfo(key=key, size_bytes=len(data), content_type=content_type, metadata=metadata or {})

    async def download(self, key):
        try:
            resp = await asyncio.to_thread(self.client.get_object, Bucket=self.bucket, Key=key)
        except self.client.exceptions.NoSuchKey as e:
            raise ObjectNotFound(key) from e
        return await asyncio.to_thread(resp["Body"].read)

    async def delete(self, key):
        await asyncio.to_thread(self.client.delete_object, Bucket=self.bucket, Key=key)

    async def list_objects(self, prefix=None):
        def _list():
            out, token = [], None
            while True:
                kw = {"Bucket": self.bucket, "Prefix": prefix or ""}
                if token:
                    kw["ContinuationToken"] = token
                resp = self.client.list_objects_v2(**kw)
                out += [ObjectInfo(key=o["Key"], size_bytes=o["Size"]) for o in resp.get("Contents", [])]
                if not resp.get("IsTruncated"):
                    return out
                token = resp["NextContinuationToken"]

        return await asyncio.to_thread(_list)

    async def get_metadata(self, key):
        try:
            h = await asyncio.to_thread(self.client.head_object, Bucket=self.bucket, Key=key)
        except Exception as e:  # botocore ClientError 404
            raise ObjectNotFound(key) from e
        return ObjectInfo(key=key, size_bytes=h["ContentLength"], content_type=h.get("ContentType"),
                          metadata=h.get("Metadata", {}))

    async def generate_signed_url(self, key, expires_in=3600):
        return await asyncio.to_thread(
            self.client.generate_presigned_url, "get_object",
            Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=expires_in,
        )

    async def health_check(self):
        try:
            await asyncio.to_thread(self.client.head_bucket, Bucket=self.bucket)
            return True
        except Exception:
            return False
