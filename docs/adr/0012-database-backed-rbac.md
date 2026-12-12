# ADR-0012: Database-backed roles and permissions, code-owned enforcement

- **Status:** Accepted (owner approved 2026-12-12)
- **Date:** 2026-12-12
- **Deciders:** product owner, project lead
- **Owner decision:** no separate super-admin screen yet; T03 API first, T07 UI only if the scope justifies it.
- **Related:** `docs/architecture/DATA_MODEL_REVIEW.md` §2; `SPEC/13_RBAC_MATRIX.md`

## Context

The initial schema hardcoded `users.role` with a CHECK constraint and a single role per user.
The product needs configurable roles, permissions, scoped assignments, an admin panel, and a
future corporate identity provider. Business rules must not live in the database, but the
role/permission mapping must be editable without a release.

## Decision

1. **`permissions`** is a code-seeded catalogue of capabilities (`leave.request.decide`,
   `employee.read`, `admin.role.manage`, …). Code checks the `permission_code`; the table exists
   for the admin matrix and audit. Admins cannot create permission codes that no code path
   checks.
2. **`roles`** is configuration: `(organization_id, code, scope_kind, rank, is_system)`. System
   roles are protected from deletion; their permission sets change only with audit and
   confirmation.
3. **`role_permissions`** maps roles to permissions.
4. **`user_role_assignments`** maps users to roles with `scope_type`, `scope_id`,
   `valid_from/valid_to`, `granted_by`, and a reason. Scope belongs to the assignment, not the
   role.
5. **`agent_token_scopes`** replaces the `text[]` column; agent scopes stay a separate principal
   constraint, intersected with roles at call time.
6. **Delegation** remains a separate business authority grant with its own scope vocabulary.
7. **Enforcement** is a domain/application service: authenticate → resolve assignments and
   delegation → intersect token scopes → apply ABAC scope → apply SoD. SoD and routing are code,
   never triggers or CHECK constraints.
8. **Administration** becomes its own bounded context (`administration`) with role, assignment,
   reference-label, calendar, and policy use cases.

## Consequences

- Roles can be configured without a migration; permissions remain honest because code owns them.
- Every authorization path is testable as a matrix (role × permission × scope × state).
- Role changes must invalidate a cache and write an audit/outbox event.
- T03 grows by about 1.5 h; T07 gains the admin UI.
- `users.role` is dropped in migration `0002`; seed assigns roles through
  `user_role_assignments`.
- Deny rules and role inheritance are deliberately out of scope until a concrete need appears.

## Alternatives considered

- **Keep the CHECK and hardcoded roles:** rejected; contradicts the configurable admin
  requirement.
- **Free-form permissions created in the admin UI:** rejected; dead permissions that no code
  checks create a false sense of security.
- **Role inheritance/deny rules from day one:** rejected; YAGNI and hard to reason about.
- **Authorization in SQL views/triggers:** rejected; business logic in the database.
