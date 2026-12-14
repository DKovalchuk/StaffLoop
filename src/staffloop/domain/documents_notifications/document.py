"""Document vocabulary shared by the render pipeline (SPEC/16_DOCUMENTS.md).

The document families, the statuses the `documents` row can take, the `ordin` order types and
the translated-document notice are normative values from SPEC/02, SPEC/16 and SPEC/07 §8. They
live in the domain so that the application, the renderer and the tests cannot drift.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from staffloop.domain.shared.entity import AggregateRoot
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.events import DomainEvent
from staffloop.domain.shared.ids import new_id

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


DOCUMENT_PREFIX = {
    DocumentFamily.OFFER: "OF",
    DocumentFamily.CIM: "CIM",
    DocumentFamily.ORDIN: "ORD",
    DocumentFamily.ADEVERINTA: "ADE",
}
_DOC_NUMBER = re.compile(r"^(OF|CIM|ORD|ADE)-\d{4}-\d{4}$")
_HASH = re.compile(r"^[0-9a-f]{64}$")


def _require_aware(value: datetime, code: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvariantViolation(code)


def _require_hash(value: str, code: str) -> None:
    if not isinstance(value, str) or not _HASH.match(value):
        raise InvariantViolation(code)


@dataclass(eq=False, kw_only=True)
class Document(AggregateRoot[UUID]):
    """Generated DOCX artifact; immutable after ``generated`` (INV-DOC-01/02)."""

    organization_id: UUID
    family: DocumentFamily
    locale: str
    template_id: UUID
    template_version: int
    template_sha256: str
    doc_number: str
    issued_on: date
    generated_at: datetime
    created_at: datetime
    updated_at: datetime
    file_name: str
    storage_key: str
    size_bytes: int
    sha256: str
    status: DocumentStatus = DocumentStatus.GENERATED
    order_type: OrderType | None = None
    employee_id: UUID | None = None
    candidate_id: UUID | None = None
    offer_id: UUID | None = None
    request_id: UUID | None = None
    offboarding_case_id: UUID | None = None
    mime_type: str = DOCX_MIME_TYPE
    voided_at: datetime | None = None
    voided_reason: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.family, DocumentFamily):
            raise InvariantViolation("document.family.invalid")
        if self.locale not in DOCUMENT_LOCALES:
            raise InvariantViolation("document.locale.invalid")
        if not isinstance(self.status, DocumentStatus):
            raise InvariantViolation("document.status.invalid")
        if self.order_type is not None and not isinstance(self.order_type, OrderType):
            raise InvariantViolation("document.order_type.invalid")
        if self.family is DocumentFamily.ORDIN and self.order_type is None:
            raise InvariantViolation("document.order_type.required")
        if self.family is not DocumentFamily.ORDIN and self.order_type is not None:
            raise InvariantViolation("document.order_type.forbidden")
        if not any(
            (
                self.employee_id,
                self.candidate_id,
                self.offer_id,
                self.request_id,
                self.offboarding_case_id,
            )
        ):
            raise InvariantViolation("document.subject.required")
        if not isinstance(self.template_version, int) or self.template_version < 1:
            raise InvariantViolation("document.template_version.invalid")
        _require_hash(self.template_sha256, "document.template_sha256.invalid")
        _require_hash(self.sha256, "document.sha256.invalid")
        if not _DOC_NUMBER.match(self.doc_number):
            raise InvariantViolation("document.doc_number.invalid")
        if not self.doc_number.startswith(f"{DOCUMENT_PREFIX[self.family]}-"):
            raise InvariantViolation("document.doc_number.family")
        if not isinstance(self.issued_on, date) or isinstance(self.issued_on, datetime):
            raise InvariantViolation("document.issued_on.invalid")
        for value, code in (
            (self.generated_at, "document.generated_at.naive"),
            (self.created_at, "document.created_at.naive"),
            (self.updated_at, "document.updated_at.naive"),
        ):
            _require_aware(value, code)
        if not isinstance(self.size_bytes, int) or self.size_bytes <= 0:
            raise InvariantViolation("document.size_bytes.invalid")
        if not self.file_name.strip() or not self.storage_key.strip():
            raise InvariantViolation("document.storage.invalid")
        if self.storage_key.startswith("/") or ".." in self.storage_key.split("/"):
            raise InvariantViolation("document.storage.invalid")
        if self.mime_type != DOCX_MIME_TYPE:
            raise InvariantViolation("document.mime_type.invalid")
        if self.status is DocumentStatus.VOIDED:
            if self.voided_at is None or not (self.voided_reason or "").strip():
                raise InvariantViolation("document.void.fields_required")
            _require_aware(self.voided_at, "document.voided_at.naive")

    @classmethod
    def generate(
        cls,
        *,
        id: UUID,
        organization_id: UUID,
        family: DocumentFamily,
        locale: str,
        template_id: UUID,
        template_version: int,
        template_sha256: str,
        doc_number: str,
        issued_on: date,
        generated_at: datetime,
        created_at: datetime,
        updated_at: datetime,
        file_name: str,
        storage_key: str,
        size_bytes: int,
        sha256: str,
        order_type: OrderType | None = None,
        employee_id: UUID | None = None,
        candidate_id: UUID | None = None,
        offer_id: UUID | None = None,
        request_id: UUID | None = None,
        offboarding_case_id: UUID | None = None,
        mime_type: str = DOCX_MIME_TYPE,
    ) -> Document:
        """Create a generated document and record ``document.generated``."""
        document = cls(
            id=id,
            version=0,
            organization_id=organization_id,
            family=family,
            locale=locale,
            template_id=template_id,
            template_version=template_version,
            template_sha256=template_sha256,
            doc_number=doc_number,
            issued_on=issued_on,
            generated_at=generated_at,
            created_at=created_at,
            updated_at=updated_at,
            file_name=file_name,
            storage_key=storage_key,
            size_bytes=size_bytes,
            sha256=sha256,
            order_type=order_type,
            employee_id=employee_id,
            candidate_id=candidate_id,
            offer_id=offer_id,
            request_id=request_id,
            offboarding_case_id=offboarding_case_id,
            mime_type=mime_type,
        )
        document.record(
            DomainEvent(
                event_id=new_id(),
                event_type="document.generated",
                event_version=1,
                occurred_at=generated_at,
                aggregate_type="document",
                aggregate_id=id,
                aggregate_version=0,
                actor_type="system",
                payload={
                    "family": family.value,
                    "locale": locale,
                    "template_id": str(template_id),
                    "template_version": template_version,
                    "template_sha256": template_sha256,
                    "doc_number": doc_number,
                    "sha256": sha256,
                    "size_bytes": size_bytes,
                    "order_type": order_type.value if order_type else None,
                },
            )
        )
        return document

    @classmethod
    def reconstitute(cls, **fields: object) -> Document:
        """Rebuild a document from storage without recording events."""
        fields.pop("_events", None)
        return cls(**fields)  # type: ignore[arg-type]

    def void(self, *, reason: str, now: datetime) -> None:
        """Void a generated document; corrections create a new document."""
        if self.status is not DocumentStatus.GENERATED:
            raise InvariantViolation("document.void.status")
        if not reason.strip():
            raise InvariantViolation("document.void.reason")
        self.status = DocumentStatus.VOIDED
        self.voided_at = now
        self.voided_reason = reason
        self.updated_at = now
        self.version += 1
        self.record(
            DomainEvent(
                event_id=new_id(),
                event_type="document.voided",
                event_version=1,
                occurred_at=now,
                aggregate_type="document",
                aggregate_id=self.id,
                aggregate_version=self.version,
                actor_type="system",
                payload={"doc_number": self.doc_number, "reason": reason},
            )
        )


@dataclass(eq=False, kw_only=True)
class DocumentTemplate(AggregateRoot[UUID]):
    """One versioned, locale-specific reviewed template (SPEC/16 §2)."""

    organization_id: UUID
    family: DocumentFamily
    locale: str
    template_version: int
    storage_key: str
    file_name: str
    sha256: str
    fields: Mapping[str, object]
    published_at: datetime
    created_at: datetime
    updated_at: datetime
    is_active: bool = True
    retired_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.family, DocumentFamily):
            raise InvariantViolation("document_template.family.invalid")
        if self.locale not in DOCUMENT_LOCALES:
            raise InvariantViolation("document_template.locale.invalid")
        if not isinstance(self.template_version, int) or self.template_version < 1:
            raise InvariantViolation("document_template.version.invalid")
        _require_hash(self.sha256, "document_template.sha256.invalid")
        if not self.storage_key.strip() or not self.file_name.strip():
            raise InvariantViolation("document_template.storage.invalid")
        if not isinstance(self.fields, Mapping):
            raise InvariantViolation("document_template.fields.invalid")
        for value, code in (
            (self.published_at, "document_template.published_at.naive"),
            (self.created_at, "document_template.created_at.naive"),
            (self.updated_at, "document_template.updated_at.naive"),
        ):
            _require_aware(value, code)
        if self.retired_at is not None:
            _require_aware(self.retired_at, "document_template.retired_at.naive")

    @classmethod
    def register(
        cls,
        *,
        id: UUID,
        organization_id: UUID,
        family: DocumentFamily,
        locale: str,
        template_version: int,
        storage_key: str,
        file_name: str,
        sha256: str,
        fields: Mapping[str, object],
        published_at: datetime,
        created_at: datetime,
        updated_at: datetime,
    ) -> DocumentTemplate:
        return cls(
            id=id,
            organization_id=organization_id,
            family=family,
            locale=locale,
            template_version=template_version,
            storage_key=storage_key,
            file_name=file_name,
            sha256=sha256,
            fields=dict(fields),
            published_at=published_at,
            created_at=created_at,
            updated_at=updated_at,
        )

    @classmethod
    def reconstitute(cls, **fields: object) -> DocumentTemplate:
        fields.pop("_events", None)
        return cls(**fields)  # type: ignore[arg-type]

    def retire(self, *, now: datetime) -> None:
        if not self.is_active:
            raise InvariantViolation("document_template.retire.status")
        self.is_active = False
        self.retired_at = now
        self.updated_at = now
        self.version += 1


def format_document_number(family: DocumentFamily, year: int, sequence: int) -> str:
    """Format the canonical ``PFX-YYYY-NNNN`` number (SPEC/16 §3)."""
    if not isinstance(family, DocumentFamily):
        raise InvariantViolation("document.number.family_invalid")
    if sequence < 1 or sequence > 9999:
        raise InvariantViolation("document.number.exhausted")
    return f"{DOCUMENT_PREFIX[family]}-{year:04d}-{sequence:04d}"


DOCUMENT_READER_ROLES = frozenset({"hr", "director"})


def document_readable_by(
    document: Document, *, employee_id: UUID | None, roles: set[str] | frozenset[str]
) -> bool:
    """SPEC/13 row 26: the owning employee, hr and director read a document; others get 404."""
    if roles & DOCUMENT_READER_ROLES:
        return True
    return employee_id is not None and document.employee_id == employee_id
