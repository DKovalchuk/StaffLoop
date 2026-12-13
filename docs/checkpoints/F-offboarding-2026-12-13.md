# Feature checkpoint — offboarding (T09 backend, AC-05/AC-06)

- **Date:** 2026-12-13
- **Scope:** task/feature slice T09 at the application/API boundary. UI (T07) and
  termination documents/dossier (T10) are explicitly out of this slice.
- **Level:** L3 (critical): auth/delegation, money/days, policy/notice, migrations,
  idempotency and spec changes; the checkpoint tool scored 8 and required L3.
- **Change:** 57 files; domain, application, persistence, API, one additive migration,
  seed, acceptance/integration/unit tests and a small SPEC patch.

## Evidence

| Command | Result |
|---|---|
| `make verify` | exit 0; overall branch coverage 90%, domain 91%, changed lines above the 85% gate; 1032 unit + 88 acceptance + 153 integration tests; ruff, mypy, test-quality, spec-lint and i18n-lint pass |
| `uv run pytest -m integration -q` | 153 passed, 1 skipped (DB smoke needs `TEST_DATABASE_URL`, unchanged environment skip); rerun by `make verify` |
| `uv run pytest -m acceptance -q` | 88 collected; the T09 AC-05/AC-06 suites pass inside the final verify run |
| `uv run pytest tests/integration/test_migrations.py -q` | 8 passed; upgrade to 0006, `cancelled_at` present, downgrade to base |
| `uv run alembic heads` | `0006 (head)` |
| `make security` | exit 0; bandit clean, pip-audit "No known vulnerabilities found", SBOM generated |
| `uv run python tools/spec_lint.py` | 0 errors, 0 warnings |
| `uv run lint-imports` | 3 contracts kept, 0 broken |
| EXPLAIN, active list | `Index Scan using ix_offboarding_cases_status`, 1 row, 0.024 ms |
| EXPLAIN, due cases | `Seq Scan` on the 1-row seeded table, 0.022 ms; the indexes exist and are used by the list/status path; no new index is justified for a one-row demo table |

## Test matrix (T09)

| Behaviour | Happy | Negative | Boundary | Side effects |
|---|---|---|---|---|
| Resignation | API 201, case/tasks/employee leaving | second case 409, art. 85(2) 422, non-self 403 | weekend/holiday walk-back, requested later LWD, month-end clamp | audit, events, idempotent replay, request row |
| Notice calculator | 14 calendar days, 1 calendar month | missing rule, art 85.2, earlier/weekend requested LWD | leap-free 2026 golden vectors, holiday overlap | frozen notice fields |
| Compensation | all buckets, 84/17.75/5.5 vectors | negative bucket contributes 0, invalid values | fully used/empty buckets | policy/source fields |
| Case state machine | every allowed transition | every forbidden transition, archive with open tasks, withdrawal after deadline | cancellation on day 7 | domain events, optimistic version |
| Date-X revocation | settled → terminated → archived | non-settled case stays open | exactly at LWD | sessions/tokens revoked, requests cancelled, balance released, audit |
| HR-disabled anchor | director acts through delegation | HR login denied, SoD self-separation denied | pending approver scan | audit `delegation_id` + `on_behalf_of_user_id` |
| Migration | upgrade head | downgrade base | previous head 0005 | `cancelled_at`, single head |

## Findings and decisions

| Severity | Finding | Disposition |
|---|---|---|
| decision | AC-05 needs a `cancelled` offboarding state absent from the canonical enum | lead approved; D-52, schema v6, SPEC_VERSION 1.7.0 |
| decision | `positions` has no `position_kind`; notice group needs a deterministic mapping | D-53: RBAC role → accountant/manager/director/employee; deputy remains a domain value |
| minor | Created checklist task titles are i18n keys; ru/ro/en catalogs are T12 | owned by T12 (same pattern as the T08 onboarding keys) |
| minor | `OffboardingCaseView.notice.notice_rule` is the stored `notice_basis` text; the resignation response has the structured rule code | UI can display the text; a dedicated rule-code column is not warranted for Tier-0 |
| minor | `GET /hr/offboarding` is not written to the audit chain | read auditing follows the existing T03/T06/T08 read path; no PII is exposed |
| minor | No Tier-0 withdrawal route | SPEC/05 keeps the 7-day window read-only; the application use case + acceptance test cover the scenario |
| n/a | Frontend, DOCX/dossier, Playwright e2e | T07, T10, T14 |

## Security and privacy

- No secrets, tokens, real personal data, CV or medical content added.
- Agent-token revocation uses a status/`revoked_at` update, never token plaintext.
- Authorization is server-side: resignation is self-only, list requires HR scope or an
  active HR delegation, task completion requires the assigned user.
- Idempotency guards every public mutation; task completion uses optimistic locking.
- Audit rows carry actor, role, delegation and on-behalf-of context.

## Rollback

- `alembic downgrade 0005` removes only the additive `cancelled_at` column; no existing
  column is reinterpreted. Reverting the code removes the offboarding routes and scheduler.
- The seeded `OFF-2026-001` row and rules are reseeded; no production data depends on them.
