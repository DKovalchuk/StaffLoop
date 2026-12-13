"""Immutable local document storage (SPEC/16_DOCUMENTS.md §8)."""

from __future__ import annotations

import stat
from hashlib import sha256
from pathlib import Path

import pytest

from staffloop.application.documents.errors import (
    DocumentStorageConflict,
    DocumentStorageInvalidKey,
    DocumentStorageNotFound,
    DocumentTooLarge,
)
from staffloop.infrastructure.documents.storage import LocalDocumentStorage

pytestmark = pytest.mark.unit

KEY = "documents/01000000-0000-4000-8000-000000000001/2026/12/doc-id/hash.docx"


@pytest.fixture
def storage(tmp_path: Path) -> LocalDocumentStorage:
    return LocalDocumentStorage(tmp_path / "documents")


def test_put_writes_a_read_only_file_and_returns_its_hash(
    storage: LocalDocumentStorage, tmp_path: Path
) -> None:
    data = b"immutable document bytes"
    stored = storage.put_immutable(KEY, data)

    path = tmp_path / "documents" / KEY
    assert stored.sha256 == sha256(data).hexdigest()
    assert stored.size_bytes == len(data)
    assert path.read_bytes() == data
    assert stat.S_IMODE(path.stat().st_mode) == 0o440


def test_the_same_key_and_bytes_are_idempotent(storage: LocalDocumentStorage) -> None:
    first = storage.put_immutable(KEY, b"same")
    second = storage.put_immutable(KEY, b"same")

    assert first == second


def test_the_same_key_with_different_bytes_is_a_conflict(storage: LocalDocumentStorage) -> None:
    storage.put_immutable(KEY, b"first")

    with pytest.raises(DocumentStorageConflict) as error:
        storage.put_immutable(KEY, b"second")
    assert error.value.status == 409


@pytest.mark.parametrize("key", ["", "/absolute.docx", "../escape.docx", "a/../../b.docx"])
def test_keys_cannot_escape_the_root(storage: LocalDocumentStorage, key: str) -> None:
    with pytest.raises(DocumentStorageInvalidKey):
        storage.put_immutable(key, b"x")


def test_get_and_exists(storage: LocalDocumentStorage) -> None:
    storage.put_immutable(KEY, b"content")

    assert storage.exists(KEY) is True
    assert storage.get(KEY) == b"content"
    assert storage.exists("documents/missing.docx") is False
    with pytest.raises(DocumentStorageNotFound):
        storage.get("documents/missing.docx")


def test_a_symlink_escape_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "documents"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / "link").symlink_to(outside, target_is_directory=True)
    storage = LocalDocumentStorage(root)

    with pytest.raises(DocumentStorageInvalidKey):
        storage.put_immutable("link/escape.docx", b"x")


def test_a_failed_write_removes_the_partial_file(
    storage: LocalDocumentStorage, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(path: Path) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("staffloop.infrastructure.documents.storage._fsync_directory", boom)
    with pytest.raises(OSError):
        storage.put_immutable(KEY, b"data")
    assert (tmp_path / "documents" / KEY).exists() is False


def test_the_size_limit_is_enforced(tmp_path: Path) -> None:
    storage = LocalDocumentStorage(tmp_path / "documents", max_bytes=4)

    with pytest.raises(DocumentTooLarge) as error:
        storage.put_immutable(KEY, b"12345")
    assert error.value.status == 413
    assert error.value.size_bytes == 5
    assert error.value.limit == 4
