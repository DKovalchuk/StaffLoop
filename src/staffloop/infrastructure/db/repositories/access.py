"""Read model for the authenticated principal profile.

T03a resolves the account, its person/employee link, role codes, and the employee org unit.
Role grants with ABAC scopes, delegations, and approver-directory queries arrive with the
RBAC and delegation slice.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.application.ports.identity import AccessProfile, ApplicationError


class SqlAccessDirectory:
    """SQL implementation of the principal profile read model."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def default_organization_id(self) -> UUID:
        organization_id: UUID | None = self._session.execute(
            text("SELECT id FROM organizations ORDER BY created_at, id LIMIT 1")
        ).scalar_one_or_none()
        if organization_id is None:
            raise ApplicationError("organization_required", status=500)
        return organization_id

    def load_profile(self, user_id: UUID, *, now: datetime) -> AccessProfile | None:
        del now  # validity windows belong to the RBAC slice
        user = self._session.execute(
            text(
                "SELECT u.id, u.organization_id, u.person_id, u.status, u.version, "
                "u.preferred_locale, p.email, p.first_name, p.last_name "
                "FROM users u JOIN people p ON p.id = u.person_id WHERE u.id = :user_id"
            ),
            {"user_id": user_id},
        ).one_or_none()
        if user is None:
            return None
        employee = self._session.execute(
            text(
                "SELECT id, org_unit_id FROM employees "
                "WHERE organization_id = :org AND person_id = :person AND status <> 'alumni' "
                "ORDER BY hire_date DESC LIMIT 1"
            ),
            {"org": user.organization_id, "person": user.person_id},
        ).one_or_none()
        roles = self._session.execute(
            text(
                "SELECT r.code, r.rank FROM user_role_assignments a "
                "JOIN roles r ON r.id = a.role_id "
                "WHERE a.user_id = :user_id ORDER BY r.rank DESC, r.code"
            ),
            {"user_id": user_id},
        ).all()
        display_name = f"{user.first_name} {user.last_name}".strip()
        return AccessProfile(
            user_id=user.id,
            organization_id=user.organization_id,
            person_id=user.person_id,
            user_version=user.version,
            email=user.email or "",
            display_name=display_name,
            employee_id=employee.id if employee is not None else None,
            org_unit_ids=(employee.org_unit_id,) if employee is not None else (),
            role_codes=tuple(row.code for row in roles),
            primary_role_code=roles[0].code if roles else None,
            preferred_locale=user.preferred_locale or "ru",
            is_active=user.status == "active",
        )
