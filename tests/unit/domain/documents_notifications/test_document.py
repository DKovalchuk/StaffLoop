"""Document and DocumentTemplate invariants (AC-11, SPEC/02, INV-DOC-01/02)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

import pytest

from staffloop.core.clock import BUSINESS_TIMEZONE
from staffloop.domain.documents_notifications.document import (
    DOCX_MIME_TYPE,
    Document,
    DocumentFamily,
    DocumentStatus,
    DocumentTemplate,
    OrderType,
    format_document_number,
)
from staffloop.domain.shared.errors import InvariantViolation

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=BUSINESS_TIMEZONE)
LATER = datetime(2026, 12, 14, 10, 0, tzinfo=BUSINESS_TIMEZONE)
ORG_ID = UUID("01000000-0000-4000-8000-000000000001")
TEMPLATE_ID = UUID("1a000000-0000-4000-8000-000000000001")
EMPLOYEE_ID = UUID("06000000-0000-4000-8000-000000000001")
SHA = "a" * 64


def document(**overrides: object) -> Document:
    values: dict[str, object] = {
        "id": uuid4(),
        "organization_id": ORG_ID,
        "family": DocumentFamily.CIM,
        "locale": "ro",
        "template_id": TEMPLATE_ID,
        "template_version": 1,
        "template_sha256": SHA,
        "sha256": SHA,
        "doc_number": "CIM-2026-0001",
        "issued_on": NOW.date(),
        "generated_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
        "employee_id": EMPLOYEE_ID,
        "file_name": "StaffLoop_CIM_CIM-2026-0001_ro.docx",
        "storage_key": f"documents/{ORG_ID}/2026/12/{uuid4()}/{SHA}.docx",
        "size_bytes": 2048,
    }
    values.update(overrides)
    return Document.generate(**values)  # type: ignore[arg-type]


def test_generate_marks_the_document_generated_and_records_the_event() -> None:
    doc = document()

    assert doc.status is DocumentStatus.GENERATED
    assert doc.mime_type == DOCX_MIME_TYPE
    events = doc.pull_events()
    assert len(events) == 1
    assert events[0].event_type == "document.generated"
    assert events[0].payload["doc_number"] == "CIM-2026-0001"
    assert events[0].payload["sha256"] == SHA
    assert "Popescu" not in str(events[0].payload)


def test_ordin_requires_an_order_type_and_other_families_forbid_it() -> None:
    with pytest.raises(InvariantViolation, match="document.order_type.required"):
        document(family=DocumentFamily.ORDIN, doc_number="ORD-2026-0001")
    with pytest.raises(InvariantViolation, match="document.order_type.forbidden"):
        document(order_type=OrderType.LEAVE)

    order = document(
        family=DocumentFamily.ORDIN,
        order_type=OrderType.LEAVE,
        doc_number="ORD-2026-0001",
    )
    assert order.order_type is OrderType.LEAVE


def test_a_document_needs_at_least_one_subject_link() -> None:
    with pytest.raises(InvariantViolation, match="document.subject.required"):
        document(employee_id=None)


def test_hash_number_version_and_timestamp_shapes_are_validated() -> None:
    with pytest.raises(InvariantViolation, match="document.sha256.invalid"):
        document(sha256="not-a-hash")
    with pytest.raises(InvariantViolation, match="document.doc_number.invalid"):
        document(doc_number="CIM-26-1")
    with pytest.raises(InvariantViolation, match="document.template_version.invalid"):
        document(template_version=0)
    with pytest.raises(InvariantViolation, match="document.generated_at.naive"):
        document(generated_at=datetime(2026, 12, 13, 10, 0))


def test_structural_field_types_are_validated() -> None:
    base = document().__dict__
    cases = [
        ({"family": "offer"}, "document.family.invalid"),
        ({"locale": "de"}, "document.locale.invalid"),
        ({"status": "generated"}, "document.status.invalid"),
        ({"order_type": "leave"}, "document.order_type.invalid"),
        ({"issued_on": NOW}, "document.issued_on.invalid"),
        ({"size_bytes": 0}, "document.size_bytes.invalid"),
        ({"file_name": ""}, "document.storage.invalid"),
        ({"storage_key": "/absolute"}, "document.storage.invalid"),
        ({"mime_type": "application/pdf"}, "document.mime_type.invalid"),
        ({"status": DocumentStatus.VOIDED}, "document.void.fields_required"),
        (
            {
                "status": DocumentStatus.VOIDED,
                "voided_at": datetime(2026, 12, 13, 10, 0),
                "voided_reason": "x",
            },
            "document.voided_at.naive",
        ),
    ]
    for overrides, code in cases:
        with pytest.raises(InvariantViolation, match=code):
            Document.reconstitute(**{**base, **overrides})


def test_document_number_prefix_must_match_the_family() -> None:
    with pytest.raises(InvariantViolation, match="document.doc_number.family"):
        document(doc_number="OF-2026-0001")


def test_void_marks_the_document_and_records_the_event() -> None:
    doc = document()
    doc.pull_events()

    doc.void(reason="Reissued after a correction", now=LATER)

    assert doc.status is DocumentStatus.VOIDED
    assert doc.voided_at == LATER
    events = doc.pull_events()
    assert [event.event_type for event in events] == ["document.voided"]
    assert events[0].payload["reason"] == "Reissued after a correction"


def test_void_requires_a_reason_and_cannot_be_repeated() -> None:
    doc = document()
    with pytest.raises(InvariantViolation, match="document.void.reason"):
        doc.void(reason="  ", now=LATER)

    doc.void(reason="Reissued", now=LATER)
    with pytest.raises(InvariantViolation, match="document.void.status"):
        doc.void(reason="Again", now=LATER)


def test_reconstitute_does_not_record_events() -> None:
    doc = document()
    doc.pull_events()

    restored = Document.reconstitute(
        **{**doc.__dict__, "status": DocumentStatus.GENERATED, "voided_at": None}
    )

    assert restored.id == doc.id
    assert restored.has_events is False


def template(**overrides: object) -> DocumentTemplate:
    values: dict[str, object] = {
        "id": TEMPLATE_ID,
        "organization_id": ORG_ID,
        "family": DocumentFamily.OFFER,
        "locale": "ru",
        "template_version": 1,
        "storage_key": "templates/documents/offer/ru/v1.docx",
        "file_name": "offer_ru_v1.docx",
        "sha256": SHA,
        "fields": {"candidate.full_name": "string"},
        "published_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return DocumentTemplate.register(**values)  # type: ignore[arg-type]


def test_template_registration_validates_and_retires() -> None:
    registered = template()
    assert registered.is_active is True

    registered.retire(now=LATER)
    assert registered.is_active is False
    assert registered.retired_at == LATER
    with pytest.raises(InvariantViolation, match="document_template.sha256.invalid"):
        template(sha256="bad")


def test_template_validation_reconstitute_and_repeated_retire() -> None:
    registered = template()
    base = registered.__dict__
    cases = [
        ({"family": "offer"}, "document_template.family.invalid"),
        ({"locale": "de"}, "document_template.locale.invalid"),
        ({"template_version": 0}, "document_template.version.invalid"),
        ({"storage_key": "  "}, "document_template.storage.invalid"),
        ({"fields": []}, "document_template.fields.invalid"),
        ({"published_at": datetime(2026, 12, 13, 10, 0)}, "published_at.naive"),
        ({"retired_at": datetime(2026, 12, 13, 10, 0)}, "retired_at.naive"),
    ]
    for overrides, code in cases:
        with pytest.raises(InvariantViolation, match=code):
            DocumentTemplate.reconstitute(**{**base, **overrides})

    restored = DocumentTemplate.reconstitute(**base)
    assert restored.id == registered.id
    registered.retire(now=LATER)
    with pytest.raises(InvariantViolation, match="document_template.retire.status"):
        registered.retire(now=LATER)


def test_document_number_formatting_boundaries() -> None:
    assert format_document_number(DocumentFamily.OFFER, 2026, 1) == "OF-2026-0001"
    for sequence in (0, 10000):
        with pytest.raises(InvariantViolation, match="document.number.exhausted"):
            format_document_number(DocumentFamily.OFFER, 2026, sequence)
    with pytest.raises(InvariantViolation, match="document.number.family_invalid"):
        format_document_number("offer", 2026, 1)  # type: ignore[arg-type]
