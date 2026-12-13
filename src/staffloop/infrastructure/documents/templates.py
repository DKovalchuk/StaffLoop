"""Read reviewed template files from the repository tree (SPEC/16 §2)."""

from __future__ import annotations

from pathlib import Path

from staffloop.application.documents.errors import DocumentRenderError


class FileTemplateSource:
    def __init__(self, root: Path) -> None:
        self._root = Path(root).resolve()

    def get(self, storage_key: str) -> bytes:
        path = (self._root / storage_key).resolve()
        if self._root not in path.parents:
            raise DocumentRenderError()
        try:
            return path.read_bytes()
        except FileNotFoundError as error:
            raise DocumentRenderError() from error
