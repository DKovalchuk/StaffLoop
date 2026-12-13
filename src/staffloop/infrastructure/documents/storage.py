"""Local immutable document storage (SPEC/16_DOCUMENTS.md §8).

Bytes are written once with ``O_CREAT | O_EXCL``, fsynced, chmodded to ``0440`` and never
opened for write again. An existing key is success only when it holds the same bytes; a
different payload is a conflict. The root is ``var/documents`` in the demo harness.
"""

from __future__ import annotations

import os
from hashlib import sha256
from pathlib import Path

from staffloop.application.documents.errors import (
    DocumentStorageConflict,
    DocumentStorageInvalidKey,
    DocumentStorageNotFound,
    DocumentTooLarge,
)
from staffloop.application.documents.storage import StoredObject

MAX_DOCUMENT_BYTES = 5 * 1024 * 1024
_FILE_MODE = 0o440


class LocalDocumentStorage:
    """Filesystem adapter rooted outside the public static path."""

    def __init__(self, root: Path, *, max_bytes: int = MAX_DOCUMENT_BYTES) -> None:
        self._root = Path(root).resolve()
        self._max_bytes = max_bytes

    def put_immutable(self, key: str, data: bytes) -> StoredObject:
        if len(data) > self._max_bytes:
            raise DocumentTooLarge(size_bytes=len(data), limit=self._max_bytes)
        path = self._path(key)
        digest = sha256(data).hexdigest()
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            existing = path.read_bytes()
            if sha256(existing).hexdigest() != digest:
                raise DocumentStorageConflict() from None
            return StoredObject(sha256=digest, size_bytes=len(existing))
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(path, _FILE_MODE)
            _fsync_directory(path.parent)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return StoredObject(sha256=digest, size_bytes=len(data))

    def get(self, key: str) -> bytes:
        path = self._path(key)
        try:
            return path.read_bytes()
        except FileNotFoundError as error:
            raise DocumentStorageNotFound() from error

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def _path(self, key: str) -> Path:
        if not key or key.startswith("/") or ".." in key.split("/"):
            raise DocumentStorageInvalidKey()
        path = (self._root / key).resolve()
        if path != self._root and self._root not in path.parents:
            raise DocumentStorageInvalidKey()
        return path


def _fsync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
