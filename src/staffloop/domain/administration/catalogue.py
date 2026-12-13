"""Code-owned permission catalogue.

Permissions are capabilities, not configuration. Roles map to this catalogue; an
administrator cannot invent a code that no code path checks (ADR-0012). Adding a permission
requires the code check and its tests in the same change.
"""

from __future__ import annotations

PERMISSION_DEFINITIONS: tuple[tuple[str, str, str], ...] = (
    ("employee.self.read", "employee", "self.read"),
    ("employee.read", "employee", "read"),
    ("employee.read_compensation", "employee", "read_compensation"),
    ("employee.manage", "employee", "manage"),
    ("leave.request.create", "leave", "request.create"),
    ("leave.request.read_own", "leave", "request.read_own"),
    ("leave.request.read_team", "leave", "request.read_team"),
    ("leave.request.decide", "leave", "request.decide"),
    ("leave.request.veto", "leave", "request.veto"),
    ("absence.read", "absence", "read"),
    ("absence.read_medical", "absence", "read_medical"),
    ("balance.read", "balance", "read"),
    ("calendar.read_team", "calendar", "read_team"),
    ("calendar.read_company", "calendar", "read_company"),
    ("hiring.requisition.manage", "hiring", "requisition.manage"),
    ("hiring.candidate.read", "hiring", "candidate.read"),
    ("hiring.candidate.manage", "hiring", "candidate.manage"),
    ("hiring.interview.manage", "hiring", "interview.manage"),
    ("hiring.scorecard.submit", "hiring", "scorecard.submit"),
    ("hiring.offer.manage", "hiring", "offer.manage"),
    ("offboarding.initiate", "offboarding", "initiate"),
    ("offboarding.read", "offboarding", "read"),
    ("offboarding.task.complete", "offboarding", "task.complete"),
    ("offboarding.access.revoke", "offboarding", "access.revoke"),
    ("document.generate", "document", "generate"),
    ("document.read", "document", "read"),
    ("document.download", "document", "download"),
    ("dossier.download", "dossier", "download"),
    ("payroll.read", "payroll", "read"),
    ("payroll.export", "payroll", "export"),
    ("policy.read", "policy", "read"),
    ("policy.manage", "policy", "manage"),
    ("policy.override", "policy", "override"),
    ("audit.read", "audit", "read"),
    ("audit.verify", "audit", "verify"),
    ("admin.role.manage", "admin", "role.manage"),
    ("admin.assignment.manage", "admin", "assignment.manage"),
    ("admin.reference.manage", "admin", "reference.manage"),
    ("admin.calendar.manage", "admin", "calendar.manage"),
    ("admin.agent_token.manage", "admin", "agent_token.manage"),
    ("demo.control", "demo", "control"),
)

PERMISSION_CODES: frozenset[str] = frozenset(code for code, _, _ in PERMISSION_DEFINITIONS)
