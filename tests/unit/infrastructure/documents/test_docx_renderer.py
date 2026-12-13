"""Deterministic DOCX rendering and sandboxing (AC-11, SPEC/16_DOCUMENTS.md §5–§7)."""

from __future__ import annotations

import io
import zipfile
from datetime import datetime
from hashlib import sha256

import pytest
from docx import Document

from staffloop.application.documents.errors import DocumentRenderError
from staffloop.application.documents.ports import RenderRequest
from staffloop.core.clock import BUSINESS_TIMEZONE
from staffloop.domain.documents_notifications.document import DocumentFamily
from staffloop.infrastructure.documents.docx import DocxTemplateRenderer

pytestmark = pytest.mark.unit

GENERATED_AT = datetime(2026, 12, 13, 10, 0, tzinfo=BUSINESS_TIMEZONE)
DOC_NUMBER = "OF-2026-0001"


def make_template(body: str) -> bytes:
    document = Document()
    document.add_paragraph(body)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def make_context(*, locale: str = "ro", number: str = DOC_NUMBER) -> dict[str, object]:
    return {
        "doc": {
            "number": number,
            "date": "13.12.2026",
            "locale": locale,
            "template_version": 1,
        },
        "org": {"legal_name": "Demo SRL", "fiscal_code": "1000000000001"},
        "signature": {
            "employer": "Demo SRL",
            "employee": "Ana Popescu",
            "date": "13.12.2026",
        },
        "employee": {"full_name": "Ana Popescu"},
    }


def make_request(
    template: bytes,
    *,
    locale: str = "ro",
    number: str = DOC_NUMBER,
    generated_at: datetime = GENERATED_AT,
) -> RenderRequest:
    return RenderRequest(
        family=DocumentFamily.OFFER,
        locale=locale,
        doc_number=number,
        template=template,
        context=make_context(locale=locale, number=number),
        generated_at=generated_at,
    )


def document_text(content: bytes) -> str:
    document = Document(io.BytesIO(content))
    return "\n".join(paragraph.text for paragraph in document.paragraphs)


def test_render_substitutes_context_and_returns_metadata() -> None:
    template = make_template("Ofertă {{ doc.number }} pentru {{ employee.full_name }}")
    rendered = DocxTemplateRenderer().render(make_request(template))

    assert "Ofertă OF-2026-0001 pentru Ana Popescu" in document_text(rendered.content)
    assert rendered.file_name == "StaffLoop_OFFER_OF-2026-0001_ro.docx"
    assert rendered.sha256 == sha256(rendered.content).hexdigest()
    assert rendered.template_sha256 == sha256(template).hexdigest()
    assert rendered.size_bytes == len(rendered.content)
    assert rendered.content.startswith(b"PK")


def test_the_same_context_renders_byte_identical_documents() -> None:
    template = make_template("Ofertă {{ doc.number }} pentru {{ employee.full_name }}")
    renderer = DocxTemplateRenderer()

    first = renderer.render(make_request(template))
    second = renderer.render(make_request(template))

    assert first.content == second.content
    assert first.sha256 == second.sha256


def test_core_properties_use_the_frozen_generation_instant() -> None:
    template = make_template("Ofertă {{ doc.number }}")
    rendered = DocxTemplateRenderer().render(make_request(template))

    with zipfile.ZipFile(io.BytesIO(rendered.content)) as package:
        core = package.read("docProps/core.xml").decode("utf-8")

    assert "2026-12-13T08:00:00Z" in core


def test_package_metadata_and_entry_order_are_normalized() -> None:
    template = make_template("Ofertă {{ doc.number }}")
    rendered = DocxTemplateRenderer().render(make_request(template))

    with zipfile.ZipFile(io.BytesIO(rendered.content)) as package:
        entries = package.infolist()
        names = [entry.filename for entry in entries]
        assert names[:3] == ["[Content_Types].xml", "_rels/.rels", "word/document.xml"]
        assert names == [*names[:3], *sorted(names[3:])]
        assert all(entry.date_time == (1980, 1, 1, 0, 0, 0) for entry in entries)
        assert all(entry.external_attr == 0o644 << 16 for entry in entries)
        assert all(entry.compress_type == zipfile.ZIP_DEFLATED for entry in entries)


def test_a_missing_variable_is_a_render_error() -> None:
    template = make_template("Ofertă {{ missing.value }}")

    with pytest.raises(DocumentRenderError):
        DocxTemplateRenderer().render(make_request(template))


def test_unsafe_attribute_access_is_blocked_by_the_sandbox() -> None:
    template = make_template("{{ employee.__class__ }}")

    with pytest.raises(DocumentRenderError):
        DocxTemplateRenderer().render(make_request(template))


def test_only_the_trim_filter_is_available() -> None:
    template = make_template("{{ employee.full_name|upper }}")

    with pytest.raises(DocumentRenderError):
        DocxTemplateRenderer().render(make_request(template))


def test_a_corrupt_template_is_a_render_error() -> None:
    with pytest.raises(DocumentRenderError):
        DocxTemplateRenderer().render(make_request(b"not a docx package"))
