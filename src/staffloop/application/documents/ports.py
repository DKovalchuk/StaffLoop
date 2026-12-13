"""Ports of the document context (SPEC/16_DOCUMENTS.md §5, §8).

The application asks a renderer for immutable DOCX bytes; the adapter owns the docx library,
the deterministic package and the local storage. No ORM entity or arbitrary object crosses the
port: the context is a JSON-shaped mapping.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from staffloop.domain.documents_notifications.document import DocumentFamily


@dataclass(frozen=True, slots=True)
class RenderRequest:
    """One immutable render input, already assembled and formatted by the application."""

    family: DocumentFamily
    locale: str
    doc_number: str
    template: bytes = field(repr=False)
    context: Mapping[str, object] = field(repr=False)
    generated_at: datetime


@dataclass(frozen=True, slots=True)
class RenderedDocument:
    """Bytes and hashes produced by one render; storage happens afterwards."""

    file_name: str
    content: bytes = field(repr=False)
    sha256: str
    template_sha256: str
    size_bytes: int


class DocumentRenderer(Protocol):
    """Render a frozen context through one versioned template."""

    def render(self, request: RenderRequest) -> RenderedDocument: ...
