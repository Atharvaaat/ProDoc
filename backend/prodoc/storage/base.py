from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ObjectInfo:
    key: str
    size_bytes: int
    content_type: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class ObjectStorageConnector(ABC):
    """Common interface for object stores (plan §19). Business logic only ever talks to this."""

    provider: str

    @abstractmethod
    async def upload(self, data: bytes, key: str, content_type: str | None = None,
                     metadata: dict[str, str] | None = None) -> ObjectInfo: ...

    @abstractmethod
    async def download(self, key: str) -> bytes: ...

    @abstractmethod
    async def delete(self, key: str) -> None: ...

    @abstractmethod
    async def list_objects(self, prefix: str | None = None) -> list[ObjectInfo]: ...

    @abstractmethod
    async def get_metadata(self, key: str) -> ObjectInfo: ...

    async def generate_signed_url(self, key: str, expires_in: int = 3600) -> str | None:
        """Pre-signed URL, or None if the backend can't issue one (API then streams the bytes)."""
        return None

    async def health_check(self) -> bool:
        return True


class ObjectNotFound(KeyError):
    pass
