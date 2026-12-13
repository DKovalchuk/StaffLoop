"""Document vocabulary shared by the render pipeline (SPEC/16_DOCUMENTS.md).

The document families, the statuses the `documents` row can take and the `ordin` order types
are normative values from SPEC/02 and SPEC/16. They live in the domain so that the
application, the renderer and the tests cannot drift.
"""

from __future__ import annotations

from enum import StrEnum

DOCUMENT_LOCALES = frozenset({"ru", "ro", "en"})
DOCX_MIME_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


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
