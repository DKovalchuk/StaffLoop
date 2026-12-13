"""Pre-render validation of the frozen document context (SPEC/16_DOCUMENTS.md §5.1).

The renderer receives only JSON-shaped values: dates, money and numbers are formatted by the
application formatter before this check. A missing field fails with 422 and nothing is stored.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping

from staffloop.application.documents.errors import DocumentContextInvalid
from staffloop.application.documents.ports import RenderRequest
from staffloop.domain.documents_notifications.document import DOCUMENT_LOCALES

_DOC_NUMBER = re.compile(r"^[A-Z]{2,6}-\d{4}-\d{4,}$")
_REQUIRED_DOC_FIELDS = ("number", "date", "locale", "template_version")
_REQUIRED_SIGNATURE_FIELDS = ("employer", "employee", "date")
_ALLOWED_SCALARS = (str, int, float, bool, type(None))


def validate_render_request(request: RenderRequest) -> None:
    """Raise ``DocumentContextInvalid`` with every failing field, never only the first."""
    fields: list[str] = []
    if request.locale not in DOCUMENT_LOCALES:
        fields.append("locale")
    if not request.doc_number or not _DOC_NUMBER.match(request.doc_number):
        fields.append("doc.number")
    if request.generated_at.tzinfo is None or request.generated_at.utcoffset() is None:
        fields.append("generated_at")
    if not request.template:
        fields.append("template")

    context = request.context
    if not isinstance(context, Mapping):
        raise DocumentContextInvalid(["context"])
    _require_json_value(context, "context", fields)

    doc = context.get("doc")
    if not isinstance(doc, Mapping):
        fields.append("doc")
    else:
        for key in _REQUIRED_DOC_FIELDS:
            if key not in doc:
                fields.append(f"doc.{key}")
        if doc.get("number") != request.doc_number:
            fields.append("doc.number")
        if doc.get("locale") != request.locale:
            fields.append("doc.locale")
        template_version = doc.get("template_version")
        if not isinstance(template_version, int) or template_version < 1:
            fields.append("doc.template_version")
        date_value = doc.get("date")
        if not isinstance(date_value, str) or not date_value.strip():
            fields.append("doc.date")

    org = context.get("org")
    if not isinstance(org, Mapping):
        fields.append("org")
    else:
        for key in ("legal_name", "fiscal_code"):
            if not _non_empty_str(org.get(key)):
                fields.append(f"org.{key}")

    signature = context.get("signature")
    if not isinstance(signature, Mapping):
        fields.append("signature")
    else:
        for key in _REQUIRED_SIGNATURE_FIELDS:
            if not _non_empty_str(signature.get(key)):
                fields.append(f"signature.{key}")

    if fields:
        raise DocumentContextInvalid(sorted(set(fields)))


def _non_empty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _require_json_value(value: object, path: str, fields: list[str]) -> None:
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str) or not key:
                fields.append(path)
                continue
            _require_json_value(item, f"{path}.{key}", fields)
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _require_json_value(item, f"{path}[{index}]", fields)
        return
    if isinstance(value, _ALLOWED_SCALARS):
        try:
            json.dumps(value, allow_nan=False)
        except (TypeError, ValueError):
            fields.append(path)
        return
    fields.append(path)
