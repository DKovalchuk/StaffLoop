"""Template catalogue contract: 12 artifacts, hashes and the placeholder manifest (AC-11)."""

from __future__ import annotations

import io
import json
import re
import zipfile
from hashlib import sha256
from pathlib import Path

import pytest
from docx import Document

from staffloop.application.documents.fields import DOCUMENT_FIELDS
from staffloop.domain.documents_notifications.document import (
    TRANSLATION_LOCALES,
    TRANSLATION_NOTICE,
    DocumentFamily,
)

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[4]
TEMPLATES = ROOT / "templates" / "documents"
MANIFEST = TEMPLATES / "manifest.json"
PLACEHOLDER = re.compile(r"{{\s*([a-z_][a-z0-9_.]*)\s*}}")
LOCALES = ("ro", "ru", "en")


def manifest_entries() -> list[dict[str, object]]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["templates"]


def test_the_catalogue_has_all_four_families_and_three_locales() -> None:
    entries = manifest_entries()

    assert len(entries) == 12
    assert {(entry["family"], entry["locale"]) for entry in entries} == {
        (family.value, locale) for family in DocumentFamily for locale in LOCALES
    }


def test_every_artifact_matches_its_manifest_hash_and_is_a_docx() -> None:
    for entry in manifest_entries():
        path = TEMPLATES / str(entry["storage_key"]).removeprefix("templates/documents/")
        assert path.is_file(), path
        assert path.suffix == ".docx"
        data = path.read_bytes()
        assert sha256(data).hexdigest() == entry["sha256"]
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            assert "word/document.xml" in package.namelist()


def test_template_placeholders_match_the_field_map_in_both_directions() -> None:
    for entry in manifest_entries():
        family = DocumentFamily(str(entry["family"]))
        path = TEMPLATES / str(entry["storage_key"]).removeprefix("templates/documents/")
        with zipfile.ZipFile(io.BytesIO(path.read_bytes())) as package:
            xml = package.read("word/document.xml").decode("utf-8")
        placeholders = set(PLACEHOLDER.findall(xml))
        required = set(DOCUMENT_FIELDS[family])

        assert placeholders == required, (family, entry["locale"])


def test_translated_templates_carry_the_notice_and_no_pdf_exists() -> None:
    assert list(TEMPLATES.rglob("*.pdf")) == []
    for entry in manifest_entries():
        locale = str(entry["locale"])
        path = TEMPLATES / str(entry["storage_key"]).removeprefix("templates/documents/")
        document = Document(io.BytesIO(path.read_bytes()))
        footer = "\n".join(paragraph.text for paragraph in document.sections[0].footer.paragraphs)
        if locale in TRANSLATION_LOCALES:
            assert TRANSLATION_NOTICE[locale] in footer
        assert "StaffLoop" in footer
