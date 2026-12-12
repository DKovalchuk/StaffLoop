# ADR-0016: Server sessions are an independent aggregate

- **Status:** Accepted (lead decision 2026-12-12)
- **Date:** 2026-12-12
- **Deciders:** project lead, reviewer agent
- **Related:** `SPEC/02_DOMAIN.yaml` UserSession; `SPEC/13_RBAC_MATRIX.md` §2; ADR-0011

## Context

The Phase 0 domain model listed `UserSession` as a member of the `User` aggregate. A session
is created on login, touched on every request, rotated on login, and revoked on logout,
disable, or an administrative action. Loading it with the user would load an unbounded,
high-cardinality collection for every account read, and every request-time touch would
contend on the user's optimistic-lock version.

The security rule is still aggregate-level: a disabled user must not keep a usable session.
That rule is enforced by the authentication/application service in one transaction, not by
loading every session into the user.

## Decision

`UserSession` is its own aggregate root. It references `user_id` and is persisted in
`user_sessions`, but it is not loaded by the `User` repository. Authentication loads a
session by its token hash; logout and disable revoke sessions through a session repository.
`User.disable` and the session revocation are committed in the same unit of work.

## Consequences

- User reads stay bounded; session traffic does not bump `users.version`.
- The disabled-user/session rule must be tested at the application boundary (T03) and is not
  expressible as a database constraint.
- The `user_sessions` table keeps `ON DELETE CASCADE` to the user; deleting an account
  removes its sessions.
- The domain model, not the table, changes: `SPEC/02_DOMAIN.yaml` is patched in the same PR.

## Alternatives considered

- **Keep sessions inside `User`:** rejected; unbounded graph, N+1, lock contention and
  accidental hash exposure on every user read.
- **Eventual revocation via the outbox:** rejected for authentication; a revoked session must
  stop working in the same transaction.
- **Store sessions outside the identity context:** rejected; the rule and the audit trail
  belong to identity & access.
