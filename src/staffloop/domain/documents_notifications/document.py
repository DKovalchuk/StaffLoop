"""Document vocabulary shared by the render pipeline (SPEC/16_DOCUMENTS.md).

The document families, the statuses the `documents` row can take, the `ordin` order types and
the translated-document notice are normative values from SPEC/02, SPEC/16 and SPEC/07 §8. They
live in the domain so that the application, the renderer and the tests cannot drift.
"""

from __future__ import annotations

from enum import StrEnum

DOCUMENT_LOCALES = frozenset({"ru", "ro", "en"})
TRANSLATION_LOCALES = frozenset({"ru", "en"})
DOCX_MIME_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

TRANSLATION_NOTICE: dict[str, str] = {
    "ru": "Перевод. Юридическую силу имеет оригинал на румынском языке (ro).",
    "en": "Translation. The Romanian original (ro) is legally binding.",
}


class DocumentFamily(StrEnum):
    """The four Tier-0 template families."""

    OFFER = "offer"
    CIM = "cim"
    ORDIN = "ordin"
    ADEVERINTA = "adeverinta"


class DocumentStatus(StrEnum):
    """Lifecycle of a generated document; corrections create a new document."""

    DRAFT = "draft"
    GENERATED = "generated"
    VOIDED = "voided"


class OrderType(StrEnum):
    """The `ordin` family parameter; it selects a template section, never free text."""

    LEAVE = "leave"
    TERMINATION = "termination"
    MATERNITY = "maternity"
    OTHER = "other"
