"""Offboarding application use cases (T09)."""

from staffloop.application.offboarding.cases import (
    CompleteOffboardingTask,
    ListOffboardingCases,
    WithdrawResignation,
)
from staffloop.application.offboarding.pages import (
    ReadMyOffboardingCase,
    ReadOffboardingBoard,
    ResignationEligibility,
)
from staffloop.application.offboarding.processing import ProcessOffboarding
from staffloop.application.offboarding.resignation import SubmitResignation
from staffloop.application.offboarding.separation import InitiateSeparation

__all__ = [
    "CompleteOffboardingTask",
    "InitiateSeparation",
    "ListOffboardingCases",
    "ProcessOffboarding",
    "ReadMyOffboardingCase",
    "ReadOffboardingBoard",
    "ResignationEligibility",
    "SubmitResignation",
    "WithdrawResignation",
]
