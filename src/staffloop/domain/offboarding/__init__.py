"""Offboarding bounded context: case, checklist, notice and compensation."""

from staffloop.domain.offboarding.case import OffboardingCase
from staffloop.domain.offboarding.checklist import (
    OFFBOARDING_CHECKLIST,
    OffboardingTaskSpec,
    build_offboarding_checklist,
)
from staffloop.domain.offboarding.compensation import (
    CompensationRule,
    LeaveBucket,
    unused_leave_days,
)
from staffloop.domain.offboarding.enums import (
    NoticeEffect,
    NoticeUnit,
    OffboardingReason,
    OffboardingStatus,
    OffboardingTaskStatus,
    PositionKind,
    TaskType,
)
from staffloop.domain.offboarding.notice import (
    NoticeResult,
    NoticeRule,
    NoticeRuleMissing,
    WithdrawalClosed,
    calculate_notice,
    withdrawal_allowed,
)
from staffloop.domain.offboarding.tasks import OffboardingTask

__all__ = [
    "CompensationRule",
    "LeaveBucket",
    "NoticeEffect",
    "NoticeResult",
    "NoticeRule",
    "NoticeRuleMissing",
    "NoticeUnit",
    "OFFBOARDING_CHECKLIST",
    "OffboardingCase",
    "OffboardingReason",
    "OffboardingStatus",
    "OffboardingTask",
    "OffboardingTaskSpec",
    "OffboardingTaskStatus",
    "PositionKind",
    "TaskType",
    "WithdrawalClosed",
    "build_offboarding_checklist",
    "calculate_notice",
    "unused_leave_days",
    "withdrawal_allowed",
]
