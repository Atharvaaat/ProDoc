"""Unified data connector interface (plan §19). Business logic (browse / import) only talks to this;
adding a provider means implementing an adapter, nothing else."""

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


class ConnectorError(Exception):
    """User-facing connector failure (bad config, unreachable, forbidden path). `status` = HTTP status."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


@dataclass
class RemoteObject:
    key: str
    size: int | None = None
    modified: str | None = None  # ISO-8601

    def as_dict(self) -> dict[str, Any]:
        return {"key": self.key, "size": self.size, "modified": self.modified}


class DataConnector(ABC):
    provider: str
    can_browse: bool = True

    @abstractmethod
    async def list_objects(self, prefix: str | None = None, limit: int = 1000) -> tuple[list[RemoteObject], bool]:
        """Objects under prefix, at most `limit`; returns (objects, truncated)."""

    @abstractmethod
    async def read(self, key: str, max_bytes: int) -> bytes:
        """Object bytes; raises ConnectorError if larger than max_bytes."""

    @abstractmethod
    async def _check(self) -> str:
        """Raise on failure; return a short success message."""

    async def health_check(self) -> dict[str, Any]:
        t0 = time.perf_counter()
        try:
            msg, ok = await self._check(), True
        except ConnectorError as e:
            msg, ok = str(e), False
        except Exception as e:  # noqa: BLE001 — surfaced to the user as the health message
            msg, ok = f"{type(e).__name__}: {e}", False
        return {"ok": ok, "message": msg, "latency_ms": int((time.perf_counter() - t0) * 1000)}
