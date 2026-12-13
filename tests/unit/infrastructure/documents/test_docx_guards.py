"""Pre-render context validation and post-render guards (AC-11, SPEC/16 §5.1–§5.2)."""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any

import pytest
from docx import Document

from staffloop.application.documents.errors import (
    DocumentContextInvalid,
    DocumentRenderError,
    DocumentTranslationNoticeMissing,
)
from staffloop.application.documents.ports import RenderRequest
from staffloop.application.documents.render import validate_render_request
from staffloop.core.clock import BUSINESS_TIMEZONE
from staffloop.domain.documents_notifications.document import (
    TRANSLATION_NOTICE,
    DocumentFamily,
)
from staffloop.infrastructure.documents.docx import DocxTemplateRenderer, _validate_output

pytestmark = pytest.mark.unit

GENERATED_AT = datetime(2026, 12, 13, 10, 0, tzinfo=BUSINESS_TIMEZONE)
DOC_NUMBER = "OF-2026-0001"


def make_template(body: str, *, notice: str | None = None) -> bytes:
    document = Document()
    document.add_paragraph(body)
    if notice is not None:
        document.sections[0].footer.paragraphs[0].text = notice
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def make_context(*, locale: str = "ro", number: str = DOC_NUMBER) -> dict[str, Any]:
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
    context: dict[str, Any] | None = None,
    generated_at: datetime = GENERATED_AT,
) -> RenderRequest:
    return RenderRequest(
        family=DocumentFamily.OFFER,
        locale=locale,
        doc_number=number,
        template=template,
        context=make_context(locale=locale, number=number) if context is None else context,
        generated_at=generated_at,
    )


def document_text(content: bytes) -> str:
    document = Document(io.BytesIO(content))
    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    for section in document.sections:
        parts.extend(paragraph.text for paragraph in section.footer.paragraphs)
    return "\n".join(parts)


def test_missing_required_doc_field_is_rejected() -> None:
    template = make_template("Ofertă {{ doc.number }}")
    context = make_context()
    del context["doc"]["number"]

    with pytest.raises(DocumentContextInvalid) as error:
        validate_render_request(make_request(template, context=context))

    assert "doc.number" in error.value.fields
    assert error.value.status == 422


def test_a_context_with_a_non_json_value_is_rejected() -> None:
    template = make_template("Ofertă {{ doc.number }}")
    context = make_context()
    context["employee"] = object()

    with pytest.raises(DocumentContextInvalid) as error:
        validate_render_request(make_request(template, context=context))

    assert "context.employee" in error.value.fields


def test_document_number_must_match_the_request() -> None:
    template = make_template("Ofertă {{ doc.number }}")
    context = make_context(number="OF-2026-0002")

    with pytest.raises(DocumentContextInvalid) as error:
        validate_render_request(make_request(template, context=context))

    assert "doc.number" in error.value.fields


def test_naive_generated_at_is_rejected() -> None:
    template = make_template("Ofertă {{ doc.number }}")

    with pytest.raises(DocumentContextInvalid) as error:
        validate_render_request(make_request(template, generated_at=datetime(2026, 12, 13, 10, 0)))

    assert "generated_at" in error.value.fields


def test_an_unsupported_locale_and_a_malformed_number_are_rejected() -> None:
    template = make_template("Ofertă {{ doc.number }}")

    with pytest.raises(DocumentContextInvalid) as error:
        validate_render_request(make_request(template, locale="de", number="not-a-number"))

    assert "locale" in error.value.fields
    assert "doc.number" in error.value.fields


def test_org_and_signature_blocks_are_required() -> None:
    template = make_template("Ofertă {{ doc.number }}")
    context = make_context()
    context.pop("org")
    context["signature"] = {}

    with pytest.raises(DocumentContextInvalid) as error:
        validate_render_request(make_request(template, context=context))

    assert "org" in error.value.fields
    assert "signature.employer" in error.value.fields


def test_translated_locales_require_the_translation_notice() -> None:
    template = make_template("Ofertă {{ doc.number }}")
    renderer = DocxTemplateRenderer()

    for locale in ("ru", "en"):
        with pytest.raises(DocumentTranslationNoticeMissing):
            renderer.render(make_request(template, locale=locale))


def test_a_translated_document_with_the_notice_renders() -> None:
    template = make_template(
        "Ofertă {{ doc.number }} pentru {{ employee.full_name }}",
        notice=TRANSLATION_NOTICE["en"],
    )

    rendered = DocxTemplateRenderer().render(make_request(template, locale="en"))

    assert TRANSLATION_NOTICE["en"] in document_text(rendered.content)


def test_a_literal_placeholder_marker_is_rejected() -> None:
    template = make_template("Clauză ${demo}")

    with pytest.raises(DocumentRenderError):
        DocxTemplateRenderer().render(make_request(template))


def test_multiple_context_fields_fail_in_one_pass() -> None:
    context = make_context()
    context["doc"].update({"template_version": 0, "date": ""})
    context["org"]["legal_name"] = ""
    context["signature"] = None

    with pytest.raises(DocumentContextInvalid) as error:
        validate_render_request(make_request(b"", context=context))

    assert {"template", "doc.template_version", "doc.date", "org.legal_name"} <= set(
        error.value.fields
    )
    assert "signature" in error.value.fields


def test_json_container_shapes_and_values_are_validated() -> None:
    template = make_template("Ofertă {{ doc.number }}")

    with pytest.raises(DocumentContextInvalid) as error:
        validate_render_request(make_request(template, context=[]))  # type: ignore[arg-type]
    assert error.value.fields == ("context",)

    context = make_context()
    context["bad"] = {1: "x"}
    context["ratio"] = float("nan")
    context["items"] = [1, "ok"]
    with pytest.raises(DocumentContextInvalid) as error:
        validate_render_request(make_request(template, context=context))
    assert "context.bad" in error.value.fields
    assert "context.ratio" in error.value.fields


def test_table_cells_are_included_and_invalid_packages_are_guarded() -> None:
    document = Document()
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "Angajator {{ signature.employer }}"
    buffer = io.BytesIO()
    document.save(buffer)

    rendered = DocxTemplateRenderer().render(make_request(buffer.getvalue()))
    assert "Demo SRL" in document_text(rendered.content)

    with pytest.raises(DocumentRenderError):
        _validate_output(b"not a docx package", locale="ro")
