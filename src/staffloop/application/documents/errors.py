"""Typed failures of the document pipeline (SPEC/16_DOCUMENTS.md §5)."""

from __future__ import annotations

from collections.abc import Sequence

from staffloop.application.ports.identity import ApplicationError


class DocumentContextInvalid(ApplicationError):
    """The render context is missing a required field or is not JSON-serializable."""

    def __init__(self, fields: Sequence[str]) -> None:
        self.fields = tuple(fields)
        super().__init__("document_context_invalid", status=422)


class DocumentRenderError(ApplicationError):
    """The template failed to render or the output failed validation."""

    def __init__(self, code: str = "document_render_error") -> None:
        super().__init__(code, status=500)


class DocumentTranslationNoticeMissing(DocumentRenderError):
    """A ru/en document does not carry the mandatory translation notice."""

    def __init__(self) -> None:
        super().__init__("document_translation_notice_missing")


class DocumentStorageConflict(ApplicationError):
    """The same storage key already holds different bytes."""

    def __init__(self) -> None:
        super().__init__("document_storage_conflict", status=409)


class DocumentStorageInvalidKey(ApplicationError):
    """A storage key is empty, absolute or escapes the document root."""

    def __init__(self) -> None:
        super().__init__("document_storage_key_invalid", status=500)


class DocumentStorageNotFound(ApplicationError):
    """The requested immutable object does not exist."""

    def __init__(self) -> None:
        super().__init__("document_not_found", status=404)


class DocumentTooLarge(ApplicationError):
    """The generated file exceeds the 5 MB Tier-0 document limit."""

    def __init__(self, *, size_bytes: int, limit: int) -> None:
        self.size_bytes = size_bytes
        self.limit = limit
        super().__init__("document_too_large", status=413)
