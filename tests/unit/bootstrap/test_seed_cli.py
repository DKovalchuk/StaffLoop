"""The conditional seed used by the local Docker Compose startup."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, text

from staffloop.bootstrap.seed.__main__ import main
from staffloop.bootstrap.seed.runner import database_is_empty

pytestmark = pytest.mark.unit


def _engine(tmp_path: Path):
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'seed.db'}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE organizations (id TEXT PRIMARY KEY)"))
    return engine


def test_database_is_empty_only_before_the_first_organization(tmp_path: Path) -> None:
    engine = _engine(tmp_path)
    try:
        assert database_is_empty(engine) is True
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO organizations (id) VALUES ('org-1')"))
        assert database_is_empty(engine) is False
    finally:
        engine.dispose()


def test_seed_cli_skips_a_database_that_already_has_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    engine = _engine(tmp_path)
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO organizations (id) VALUES ('org-1')"))
    engine.dispose()
    database_url = f"sqlite+pysqlite:///{tmp_path / 'seed.db'}"
    monkeypatch.setattr(
        "staffloop.bootstrap.seed.__main__.get_settings",
        lambda: SimpleNamespace(database_url=database_url),
    )

    assert main(["--if-empty"]) == 0

    captured = capsys.readouterr().out
    assert '"skipped"' in captured
    assert '"database_not_empty"' in captured


def test_seed_cli_seeds_an_empty_database(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    engine = _engine(tmp_path)
    engine.dispose()
    database_url = f"sqlite+pysqlite:///{tmp_path / 'seed.db'}"
    monkeypatch.setattr(
        "staffloop.bootstrap.seed.__main__.get_settings",
        lambda: SimpleNamespace(database_url=database_url),
    )
    calls: list[object] = []

    class FakeReport:
        def as_dict(self) -> dict[str, str]:
            return {"version": "test"}

    def fake_seed(engine: object) -> FakeReport:
        calls.append(engine)
        return FakeReport()

    monkeypatch.setattr("staffloop.bootstrap.seed.__main__.seed_all", fake_seed)

    assert main(["--if-empty"]) == 0

    assert calls
    assert '"version": "test"' in capsys.readouterr().out


def test_seed_cli_rejects_reset_with_if_empty() -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--reset", "--if-empty"])

    assert exc.value.code == 2
