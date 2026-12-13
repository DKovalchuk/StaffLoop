"""Deterministic DOCX renderer (SPEC/16_DOCUMENTS.md §5–§7).

docxtpl renders a frozen JSON context through a reviewed `.docx` template inside a Jinja2
sandbox. The package is then rewritten with fixed ZIP metadata and fixed core-property times,
so the same template plus the same context yields byte-identical output and a meaningful
SHA-256. Output validation rejects unresolved placeholders and a missing translation notice.
"""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime
from hashlib import sha256
from xml.etree import ElementTree

import docxtpl
from defusedxml import ElementTree as SafeElementTree
from docx import Document
from jinja2 import StrictUndefined
from jinja2.sandbox import SandboxedEnvironment

from staffloop.application.documents.errors import (
    DocumentRenderError,
    DocumentTranslationNoticeMissing,
)
from staffloop.application.documents.ports import RenderedDocument, RenderRequest
from staffloop.application.documents.render import validate_render_request
from staffloop.domain.documents_notifications.document import (
    TRANSLATION_LOCALES,
    TRANSLATION_NOTICE,
)

_DCTERMS = "http://purl.org/dc/terms/"
_XSI = "http://www.w3.org/2001/XMLSchema-instance"
_CORE_PART = "docProps/core.xml"
_ORDERED_FIRST = ("[Content_Types].xml", "_rels/.rels", "word/document.xml")
_UNRESOLVED_MARKERS = ("{{", "{%", "${", "<<")


def _environment() -> SandboxedEnvironment:
    environment = SandboxedEnvironment(
        undefined=StrictUndefined,
        autoescape=False,
        keep_trailing_newline=True,
    )
    environment.filters = {"trim": lambda value: str(value).strip()}
    return environment


class DocxTemplateRenderer:
    """Render one `.docx` template and normalize the package for reproducibility."""

    def render(self, request: RenderRequest) -> RenderedDocument:
        validate_render_request(request)
        template_digest = sha256(request.template).hexdigest()
        try:
            template = docxtpl.DocxTemplate(io.BytesIO(request.template))
            template.render(dict(request.context), jinja_env=_environment())
            buffer = io.BytesIO()
            template.save(buffer)
        except Exception as error:  # noqa: BLE001 - every template failure is one port failure
            raise DocumentRenderError() from error
        content = _normalize_package(buffer.getvalue(), request.generated_at)
        _validate_output(content, locale=request.locale)
        return RenderedDocument(
            file_name=f"StaffLoop_{request.family.value.upper()}_{request.doc_number}_"
            f"{request.locale}.docx",
            content=content,
            sha256=sha256(content).hexdigest(),
            template_sha256=template_digest,
            size_bytes=len(content),
        )


def _normalize_package(content: bytes, generated_at: datetime) -> bytes:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as package:
            parts = {
                name: package.read(name) for name in package.namelist() if not name.endswith("/")
            }
    except (zipfile.BadZipFile, KeyError) as error:
        raise DocumentRenderError() from error
    if any(name not in parts for name in _ORDERED_FIRST):
        raise DocumentRenderError()
    if _CORE_PART in parts:
        parts[_CORE_PART] = _normalize_core_times(parts[_CORE_PART], generated_at)
    order = [
        *_ORDERED_FIRST,
        *sorted(name for name in parts if name not in _ORDERED_FIRST),
    ]
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as package:
        for name in order:
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            package.writestr(info, parts[name])
    return output.getvalue()


def _normalize_core_times(content: bytes, generated_at: datetime) -> bytes:
    ElementTree.register_namespace(
        "cp", "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
    )
    ElementTree.register_namespace("dc", "http://purl.org/dc/elements/1.1/")
    ElementTree.register_namespace("dcterms", _DCTERMS)
    ElementTree.register_namespace("dcmitype", "http://purl.org/dc/dcmitype/")
    ElementTree.register_namespace("xsi", _XSI)
    root = SafeElementTree.fromstring(content)
    stamp = generated_at.astimezone(UTC).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    for name in ("created", "modified"):
        element = root.find(f"{{{_DCTERMS}}}{name}")
        if element is None:
            element = ElementTree.SubElement(root, f"{{{_DCTERMS}}}{name}")
        element.text = stamp
        element.set(f"{{{_XSI}}}type", "dcterms:W3CDTF")
    return ElementTree.tostring(root, encoding="utf-8", xml_declaration=True)


def _validate_output(content: bytes, *, locale: str) -> None:
    text = _document_text(content)
    if any(marker in text for marker in _UNRESOLVED_MARKERS):
        raise DocumentRenderError()
    if locale in TRANSLATION_LOCALES and TRANSLATION_NOTICE[locale] not in text:
        raise DocumentTranslationNoticeMissing()


def _document_text(content: bytes) -> str:
    try:
        document = Document(io.BytesIO(content))
    except Exception as error:  # noqa: BLE001 - an invalid package is a render failure
        raise DocumentRenderError() from error
    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.extend(paragraph.text for paragraph in cell.paragraphs)
    for section in document.sections:
        for story in (section.header, section.footer):
            parts.extend(paragraph.text for paragraph in story.paragraphs)
    return "\n".join(parts)
