"""The checkpoint tool chooses the depth and prints the required criteria."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tools.checkpoint import Change, assess, criteria_for, render_markdown

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]


def change(path: str, lines: int = 20) -> Change:
    return Change(path=path, added=lines, deleted=0)


def test_auth_task_is_deep() -> None:
    assessment = assess([change("src/staffloop/application/identity/login.py")])

    assert assessment.level == "L2"
    assert "identity" in assessment.areas
    assert any("high-impact" in reason for reason in assessment.reasons)


def test_docs_only_is_quick() -> None:
    assessment = assess([change("docs/architecture/DATA_MODEL_REVIEW.md", 200)])

    assert assessment.level == "L0"
    assert assessment.areas == {"docs": ("docs/architecture/DATA_MODEL_REVIEW.md",)}


def test_migration_is_deep() -> None:
    assessment = assess([change("migrations/versions/0002_identity.py", 200)])

    assert assessment.level == "L2"
    assert "data" in assessment.areas


def test_persistence_change_is_standard() -> None:
    assessment = assess([change("src/staffloop/infrastructure/db/mappers/employee.py", 50)])

    assert assessment.level == "L1"
    assert "persistence" in assessment.areas


def test_large_persistence_change_is_deep() -> None:
    assessment = assess([change("src/staffloop/infrastructure/db/repositories/employee.py", 500)])

    assert assessment.level == "L2"
    assert "data" not in assessment.areas


def test_large_auth_change_is_critical() -> None:
    assessment = assess([change("src/staffloop/application/identity/login.py", 500)])

    assert assessment.level == "L3"
    assert any("large change" in reason for reason in assessment.reasons)


def test_feature_scope_raises_a_medium_change() -> None:
    task = assess([change("src/staffloop/domain/people/employee.py")])
    feature = assess([change("src/staffloop/domain/people/employee.py")], scope="feature")

    assert task.level == "L1"
    assert feature.level == "L2"


def test_tests_only_is_quick() -> None:
    assessment = assess([change("tests/unit/domain/test_audit.py", 80)])

    assert assessment.level == "L0"


def test_spec_change_is_standard() -> None:
    assessment = assess([change("SPEC/13_RBAC_MATRIX.md", 30)])

    assert assessment.level == "L1"
    assert "spec" in assessment.areas


def test_release_is_always_critical() -> None:
    assert assess([change("docs/ROADMAP.md")], scope="release").level == "L3"


def test_markdown_contains_findings_and_gates() -> None:
    output = render_markdown(assess([change("migrations/versions/0002.py")]))

    assert "# Checkpoint" in output
    assert "Findings and decisions" in output
    assert "alembic heads" in output
    assert "Security and privacy" in output


def test_criteria_scale_with_level() -> None:
    assert len(criteria_for("L0")) < len(criteria_for("L2"))
    assert criteria_for("L3")[-1]["id"] == "release"


def test_json_format_from_cli() -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "checkpoint.py"),
            "--files",
            "SPEC/11_DATA_MODEL.sql",
            "--format",
            "json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["level"] in {"L1", "L2", "L3"}
    assert payload["areas"]["spec"] == ["SPEC/11_DATA_MODEL.sql"]
