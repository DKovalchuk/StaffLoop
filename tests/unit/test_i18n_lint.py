"""i18n glossary lint tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from staffloop.i18n.lint import lint_glossary


@pytest.mark.unit
def test_repository_glossary_is_clean() -> None:
    assert lint_glossary() == []


@pytest.mark.unit
def test_missing_glossary_is_reported(tmp_path: Path) -> None:
    errors = lint_glossary(tmp_path / "missing.yaml")
    assert errors and "missing glossary" in errors[0]


@pytest.mark.unit
def test_short_and_incomplete_glossary_is_reported(tmp_path: Path) -> None:
    glossary = tmp_path / "glossary.yaml"
    glossary.write_text(
        """
glossary:
  terms:
    - id: employee
      ru: сотрудник
      ro: salariat
    - id: employee
      ru: дубль
      ro: duplicat
      en: duplicate
""",
        encoding="utf-8",
    )
    errors = lint_glossary(glossary)
    assert any("missing en" in item for item in errors)
    assert any("duplicate glossary key" in item for item in errors)
    assert any("expected at least" in item for item in errors)


@pytest.mark.unit
def test_malformed_glossary_is_reported(tmp_path: Path) -> None:
    glossary = tmp_path / "glossary.yaml"
    glossary.write_text("glossary: not-a-mapping\n", encoding="utf-8")
    errors = lint_glossary(glossary)
    assert any("expected at least" in item for item in errors)
