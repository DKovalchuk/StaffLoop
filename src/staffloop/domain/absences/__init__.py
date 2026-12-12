"""Absences bounded context: type configuration, balances, validity and absences."""

from staffloop.domain.absences.absence import Absence, AbsenceStatus
from staffloop.domain.absences.absence_type import (
    ABSENCE_TYPES,
    AbsenceCode,
    AbsenceType,
    AbsenceUnit,
)
from staffloop.domain.absences.balance import LeaveBalance
from staffloop.domain.absences.validity import (
    LeaveRequestFacts,
    LeaveValidityDecision,
    LeaveValidityPolicy,
    MaternityClassification,
)

__all__ = [
    "ABSENCE_TYPES",
    "Absence",
    "AbsenceCode",
    "AbsenceStatus",
    "AbsenceType",
    "AbsenceUnit",
    "LeaveBalance",
    "LeaveRequestFacts",
    "LeaveValidityDecision",
    "LeaveValidityPolicy",
    "MaternityClassification",
]
