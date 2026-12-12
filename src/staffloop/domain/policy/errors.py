"""Typed policy-engine errors.

The policy engine is a pure function: validation errors describe a policy document that must
not be activated, evaluation errors describe a fact snapshot that cannot be trusted, and a
version error describes effective-dating ambiguity. The application maps them to the
fail-closed outcomes in SPEC/15_POLICY_ENGINE.md section 6.4.
"""

from __future__ import annotations

from staffloop.domain.shared.errors import DomainError, InvariantViolation


class PolicyValidationError(InvariantViolation):
    """A policy document, condition AST or fact snapshot is not valid."""

    code = "policy.validation_error"


class PolicyVersionError(DomainError):
    """No policy version, or more than one equally specific version, is effective."""

    code = "policy.version_not_found"


class ConditionEvaluationError(DomainError):
    """A typed leaf could not be evaluated; the engine fails closed."""

    code = "policy.evaluation_error"
