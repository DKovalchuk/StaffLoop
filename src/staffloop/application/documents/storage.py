"""Immutable document storage port (SPEC/16_DOCUMENTS.md §8).

The port has no update and no delete: a generated document is written once and read back by
key. Retention and purge are Tier-1. The adapter owns the filesystem; the application only
sees ``StoredObject``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class StoredObject:
    """What the adapter observed after an immutable write."""

    sha256: str
    size_bytes: int


class DocumentStorage(Protocol):
    """Write-once object storage keyed by the document storage key."""

    def put_immutable(self, key: str, data: bytes) -> StoredObject: ...

    def get(self, key: str) -> bytes: ...

    def exists(self, key: str) -> bool: ...
