"""Typed domain errors carry stable codes and structured details."""

from __future__ import annotations

import pytest

from staffloop.domain.shared.errors import DomainError, InvalidTransition, InvariantViolation

pytestmark = pytest.mark.unit


def test_default_code_comes_from_the_class() -> None:
    error = DomainError()
    assert error.code == "domain.error"
    assert str(error) == "domain.error"
    assert error.details == {}


def test_explicit_code_and_details_are_kept() -> None:
    error = InvariantViolation("leave.insufficient_balance", details={"available": 2})
    assert error.code == "leave.insufficient_balance"
    assert error.details == {"available": 2}
    assert str(error) == "leave.insufficient_balance"


def test_subclasses_are_domain_errors() -> None:
    assert isinstance(InvalidTransition(), DomainError)
