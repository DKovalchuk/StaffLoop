"""SQLAlchemy repositories for roles and scoped assignments."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, cast
from uuid import UUID

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from staffloop.domain.administration.assignment import UserRoleAssignment
from staffloop.domain.administration.role import Role
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.infrastructure.db.mappers.administration import (
    assignment_to_domain,
    assignment_to_row,
    role_to_domain,
    role_to_row,
)
from staffloop.infrastructure.db.tables.administration import (
    role_permissions,
    roles,
    user_role_assignments,
)


class SqlRoleRepository:
    """Load and save roles together with their permission set."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, role_id: UUID) -> Role | None:
        row = self._session.execute(select(roles).where(roles.c.id == role_id)).one_or_none()
        if row is None:
            return None
        codes = self._permission_codes(role_id)
        return role_to_domain(row, codes)

    def get_by_code(self, organization_id: UUID, code: str) -> Role | None:
        row = self._session.execute(
            select(roles).where(roles.c.organization_id == organization_id, roles.c.code == code)
        ).one_or_none()
        if row is None:
            return None
        codes = self._permission_codes(row.id)
        return role_to_domain(row, codes)

    def list_for_organization(self, organization_id: UUID) -> list[Role]:
        rows = self._session.execute(
            select(roles)
            .where(roles.c.organization_id == organization_id)
            .order_by(roles.c.rank, roles.c.code)
        ).all()
        if not rows:
            return []
        links = self._session.execute(
            select(role_permissions).where(role_permissions.c.role_id.in_([row.id for row in rows]))
        ).all()
        by_role: dict[UUID, list[str]] = defaultdict(list)
        for link in links:
            by_role[link.role_id].append(link.permission_code)
        return [role_to_domain(row, by_role[row.id]) for row in rows]

    def add(self, role: Role) -> None:
        self._session.execute(insert(roles).values(**role_to_row(role)))
        self._insert_permissions(role)
        self._session.flush()

    def save(self, role: Role, *, expected_version: int) -> None:
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(roles)
                .where(roles.c.id == role.id, roles.c.version == expected_version)
                .values(**role_to_row(role), updated_at=func.now())
            ),
        )
        if result.rowcount == 0:
            raise ConcurrencyConflict(
                "role.version.stale",
                details={"role_id": str(role.id), "expected": expected_version},
            )
        self._sync_permissions(role)
        self._session.flush()

    def _permission_codes(self, role_id: UUID) -> list[str]:
        return list(
            self._session.execute(
                select(role_permissions.c.permission_code).where(
                    role_permissions.c.role_id == role_id
                )
            ).scalars()
        )

    def _insert_permissions(self, role: Role) -> None:
        for code in sorted(role.permission_codes):
            self._session.execute(
                insert(role_permissions).values(role_id=role.id, permission_code=code)
            )

    def _sync_permissions(self, role: Role) -> None:
        existing = set(self._permission_codes(role.id))
        desired = set(role.permission_codes)
        if removed := existing - desired:
            self._session.execute(
                delete(role_permissions).where(
                    role_permissions.c.role_id == role.id,
                    role_permissions.c.permission_code.in_(removed),
                )
            )
        for code in sorted(desired - existing):
            self._session.execute(
                insert(role_permissions).values(role_id=role.id, permission_code=code)
            )


class SqlUserRoleAssignmentRepository:
    """Load and save one scoped assignment at a time."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, assignment_id: UUID) -> UserRoleAssignment | None:
        row = self._session.execute(
            select(user_role_assignments).where(user_role_assignments.c.id == assignment_id)
        ).one_or_none()
        return assignment_to_domain(row) if row is not None else None

    def list_for_user(self, user_id: UUID) -> list[UserRoleAssignment]:
        rows = self._session.execute(
            select(user_role_assignments)
            .where(user_role_assignments.c.user_id == user_id)
            .order_by(user_role_assignments.c.valid_from.desc(), user_role_assignments.c.id)
        ).all()
        return [assignment_to_domain(row) for row in rows]

    def add(self, assignment: UserRoleAssignment) -> None:
        self._session.execute(insert(user_role_assignments).values(**assignment_to_row(assignment)))
        self._session.flush()

    def save(self, assignment: UserRoleAssignment, *, expected_version: int) -> None:
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(user_role_assignments)
                .where(
                    user_role_assignments.c.id == assignment.id,
                    user_role_assignments.c.version == expected_version,
                )
                .values(**assignment_to_row(assignment), updated_at=func.now())
            ),
        )
        if result.rowcount == 0:
            raise ConcurrencyConflict(
                "assignment.version.stale",
                details={"assignment_id": str(assignment.id), "expected": expected_version},
            )
        self._session.flush()
