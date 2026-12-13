"""Typed failures of the document render pipeline (SPEC/16_DOCUMENTS.md §5)."""

from __future__ import annotations

from staffloop.application.ports.identity import ApplicationError


class DocumentRenderError(ApplicationError):
    """The template failed to render or produced an invalid DOCX package."""

    def __init__(self, code: str = "document_render_error") -> None:
        super().__init__(code, status=500)
