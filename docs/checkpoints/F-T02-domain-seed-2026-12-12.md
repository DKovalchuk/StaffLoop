# Feature checkpoint — T02 domain, schema v2 and demo seed

- Date: 2026-12-12
- Scope: `feature` (T02 slices T02a–T02b-4f)
- Level: **L2** (feature scope with the tool classifier; large seed diff covered by the
  lead-approved size exception)
- Base: `origin/main..62ce615` (PR #27, slices T02b-4e + T02b-4f)

## Criteria

### 1. Spec and acceptance
- Schema v2 and the seeded T02 sections match `SPEC/02`, `SPEC/03`, `SPEC/06`, `SPEC/11`
  and `SPEC/13`; later SPEC/06 sections remain owned by T04–T10.
- `SPEC_VERSION` is `1.2.10`; `SPEC/06` is `1.2.8`; seed version `2.2.0`, slice
  `identity_rbac_employment_absences_hiring`.
- AC-16 validity rules are pinned by domain tests; AC-10 hash-chain/tamper detection is
  covered by integration tests. AC replay and API acceptance remain T05/T04/T14.

### 2. Correctness and edges
- Employment: schedules, positions, employees, contracts, current-contract and unit-manager
  pointers.
- Leave: 15 balances, 4 coverage requirements, 2 blackout windows.
- Requests: 11 requests across 8 statuses, 4 approvals, HR maternity director approval and
  delegated HR approval.
- Absences: 5 rows including the 126-day HR maternity absence and sick pay split; the
  maternity order document/template satisfies the absence FK.
- Hiring: 3 candidate persons, requisition, 3 candidates, 1 interview, 2 blind scorecards.
- Natural-key reuse is tested for schedules, positions, employees, contracts, balances,
  coverage, blackouts, policy, requests, approvals, templates, documents, absences and
  hiring rows.

### 3. Tests and coverage
- `make test-unit` → 282 passed.
- `make test-integration` → 65 passed, 1 skipped (DB smoke without `TEST_DATABASE_URL`).
- Coverage: domain **99%**, overall **98%**; bootstrap and tests are outside the line gate.
- `make verify` → lint, type, test-quality, coverage, spec-lint and i18n green.

### 4. Security and privacy
- Synthetic data only; `.invalid` e-mails; no credentials, tokens, CV text, medical details
  or document content stored.
- `make security` green in CI; no secrets or PII in the seed.

### 5. Data and migrations
- One Alembic head `0002`; no schema change in the seed slices.
- `make demo-reset` restores the fixture and preserves migration-owned catalogues.

### 6. Architecture and code quality
- Bootstrap-only seed writes; no domain/application dependency added.
- Explicit table definitions for scheduling, requests, documents and hiring; no business
  logic in the database.
- `ruff` and `mypy` pass.

### 7. Reliability, observability, performance
- Seed reruns are idempotent at row-count level and resolve natural keys without overwriting
  ids. Replay currently refreshes `updated_at`; value-level replay stability is an owned T05
  follow-up.
- No new runtime surface, metrics or logs; the audit chain and event store are unchanged.
- Seed writes are bounded bulk upserts on a 500-row fixture; no request path changed.

### 8. i18n and operations
- No new user-facing string; `make i18n` green.
- Changelog entry and rollback statement present.

## Evidence

```text
make test-unit         → 282 passed
make test-integration  → 65 passed, 1 skipped
make verify            → domain 99%, overall 98%, spec 0/0, i18n ok
make demo-reset        → people 17, users 14, schedules 3, positions 13,
                         employees 13, contracts 13, balances 15, coverage 4,
                         blackouts 2, policy 1, requests 11, approvals 4,
                         templates 1, documents 1, absences 5, requisitions 1,
                         candidates 3, interviews 1, scorecards 2
uv run alembic heads   → 0002 (single head)
```

## Findings and decisions

| Severity | Finding | Action | Owner | Due |
|---|---|---|---|---|
| major | AC-10 replay scenarios need the policy engine and replay command | keep AC-10 open for T05 | lead | T05 |
| major | AC-16 API acceptance needs the request/validity use case | keep API acceptance for T04/T05/T14 | lead | T14 |
| minor | Seed replay refreshes `updated_at` on every row | shared `_upsert` hardening | lead | T05 |
| minor | Later SPEC/06 sections (holidays, policy rules, lifecycle, notifications, outbox) are not seeded yet | owned by T04–T10 | lead | T04–T10 |

## What would break if this feature were removed

The demo cannot exercise AC-06 (no HR maternity absence/delegation), AC-16 availability facts
(no schedules/balances) or the AC-01 hiring seed; the remaining request/absence rows would
have no employees, contracts or policy version to reference. The schema and audit chain would
remain, but every demo flow would start from an empty fixture.

## Rollback

Revert PR #27 and run `make demo-reset`; no schema migration or production data is involved.
The Alembic head remains `0002`.
