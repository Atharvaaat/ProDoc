import asyncio
import json
from pathlib import Path

from prodoc.storage.base import ObjectInfo, ObjectNotFound, ObjectStorageConnector


class LocalStorageConnector(ObjectStorageConnector):
    """Filesystem adapter for development and private deployments."""

    provider = "local"

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not p.is_relative_to(self.root):
            raise ValueError(f"object key escapes storage root: {key!r}")
        return p

    @staticmethod
    def _meta_path(p: Path) -> Path:
        return p.with_name(p.name + ".meta.json")

    async def upload(self, data, key, content_type=None, metadata=None):
        p = self._path(key)

        def _write():
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(p.name + ".tmp")
            tmp.write_bytes(data)
            tmp.replace(p)
            self._meta_path(p).write_text(
                json.dumps({"content_type": content_type, "metadata": metadata or {}})
            )

        await asyncio.to_thread(_write)
        return ObjectInfo(key=key, size_bytes=len(data), content_type=content_type, metadata=metadata or {})

    async def download(self, key):
        p = self._path(key)
        if not p.is_file():
            raise ObjectNotFound(key)
        return await asyncio.to_thread(p.read_bytes)

    async def delete(self, key):
        p = self._path(key)
        for f in (p, self._meta_path(p)):
            f.unlink(missing_ok=True)

    async def list_objects(self, prefix=None):
        base = self.root
        out = []
        for f in sorted(base.rglob("*")):
            if not f.is_file() or f.name.endswith((".meta.json", ".tmp")):
                continue
            key = f.relative_to(base).as_posix()
            if prefix and not key.startswith(prefix):
                continue
            out.append(ObjectInfo(key=key, size_bytes=f.stat().st_size))
        return out

    async def get_metadata(self, key):
        p = self._path(key)
        if not p.is_file():
            raise ObjectNotFound(key)
        meta = {}
        mp = self._meta_path(p)
        if mp.is_file():
            meta = json.loads(mp.read_text())
        return ObjectInfo(key=key, size_bytes=p.stat().st_size,
                          content_type=meta.get("content_type"), metadata=meta.get("metadata", {}))

    async def health_check(self):
        return self.root.is_dir()
