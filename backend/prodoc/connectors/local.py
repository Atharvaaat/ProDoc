"""Local filesystem connector. The root must lie inside PRODOC_LOCAL_CONNECTION_ROOTS and every key is
confined to the root (no `..`, no absolute paths, no symlinks escaping it)."""

import asyncio
import os
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from prodoc.connectors.base import ConnectorError, DataConnector, RemoteObject
from prodoc.core.config import get_settings


def allowed_roots() -> list[Path]:
    raw = get_settings().local_connection_roots or ""
    return [Path(p.strip()).expanduser().resolve() for p in raw.split(",") if p.strip()]


def check_root(root: str) -> Path:
    roots = allowed_roots()
    if not roots:
        raise ConnectorError("Local filesystem connections are disabled — set PRODOC_LOCAL_CONNECTION_ROOTS "
                             "to the directories they may read.")
    if not root or not Path(root).is_absolute():
        raise ConnectorError("'root' must be an absolute directory path.")
    p = Path(root).resolve()
    if not any(p.is_relative_to(r) for r in roots):
        raise ConnectorError(f"'{root}' is outside the allowed local connection roots.", 403)
    return p


class LocalFolderConnector(DataConnector):
    provider = "local"

    def __init__(self, root: str):
        self.root = check_root(root)

    def _path(self, key: str) -> Path:
        k = PurePosixPath(key.replace("\\", "/"))
        if not key or k.is_absolute() or ".." in k.parts:
            raise ConnectorError(f"invalid object key: {key!r}", 400)
        p = (self.root / k).resolve()
        if not p.is_relative_to(self.root):
            raise ConnectorError(f"object key escapes the connection root: {key!r}", 400)
        return p

    async def list_objects(self, prefix=None, limit=1000):
        prefix = (prefix or "").replace("\\", "/").lstrip("/")
        if ".." in PurePosixPath(prefix).parts:
            raise ConnectorError(f"invalid prefix: {prefix!r}", 400)
        # Start the walk at the deepest directory the prefix names.
        start_rel = prefix if prefix.endswith("/") else prefix.rsplit("/", 1)[0] if "/" in prefix else ""
        start = self._path(start_rel) if start_rel else self.root

        def _walk():
            out: list[RemoteObject] = []
            if not start.is_dir():
                return out, False
            for dirpath, dirnames, filenames in os.walk(start, followlinks=False):
                dirnames.sort()
                for name in sorted(filenames):
                    f = Path(dirpath) / name
                    try:
                        real = f.resolve()
                        if not real.is_relative_to(self.root) or not real.is_file():
                            continue
                        key = f.relative_to(self.root).as_posix()
                        if not key.startswith(prefix):
                            continue
                        st = real.stat()
                    except OSError:
                        continue
                    if len(out) >= limit:
                        return out, True
                    out.append(RemoteObject(key, st.st_size,
                                            datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat()))
            return out, False

        return await asyncio.to_thread(_walk)

    async def read(self, key, max_bytes):
        p = self._path(key)
        if not p.is_file():
            raise ConnectorError(f"not found: {key}", 404)
        if p.stat().st_size > max_bytes:
            raise ConnectorError("File too large", 413)
        return await asyncio.to_thread(p.read_bytes)

    async def _check(self):
        if not self.root.is_dir():
            raise ConnectorError(f"{self.root} is not a directory")
        if not os.access(self.root, os.R_OK | os.X_OK):
            raise ConnectorError(f"{self.root} is not readable")
        return f"Directory {self.root} is readable"
