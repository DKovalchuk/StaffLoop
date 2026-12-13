# F-T04 availability / leave API evidence checkpoint — 2026-12-14

Scope: **feature** (T04 availability + T05 policy + T06 requests), depth **L2 (deep)**.
Why: policy/eligibility and balances are high-impact areas; the feature checkpoint covers the
end-to-end leave flow after T16a/T16b. Change: test-only acceptance rebinding plus the
conditional-completion documentation update; no production code, schema, seed or legal value.

## 1. Spec and acceptance

- AC: AC-02, AC-03, AC-13, AC-16 (T16), plus the adjacent AC-04/AC-14 API paths exercised by
  the same request workflow.
- Feature files: `specs/features/AC-02-leave-auto-approve.feature`,
  `AC-03-leave-conflict.feature`, `AC-13-holidays.feature`, `AC-16-leave-validity.feature`.
- API boundary: `POST /api/v1/me/requests`, `/api/v1/me/sick`,
  `/api/v1/manager/requests/{id}/decide` (approve/reject/veto),
  `GET /api/v1/requests/{id}/trace`, `GET /api/v1/manager/inbox`.
- Spec patches: T16 deps `[T05, T06]`, D-56 accrual gate, SPEC/15 §14/§15, AC-13/AC-16 API
  evidence paragraphs, T04/T05/T06 conditional notes removed, SPEC_VERSION `1.8.10`.
- No route, status, canonical name, role or legal default changed.

## 2. Correctness and edge cases

Red evidence before T16b:

- `tests/acceptance/test_ac02_leave_auto_approve.py` and
  `test_ac03_leave_conflict.py` contained only policy/domain fixtures; their docstrings
  explicitly deferred the API boundary to T16.
- `test_ac13_holidays.py` and `test_ac16_leave_validity.py` similarly bound the availability/
  validity domain services, not the request API.

Green evidence:

- AC-02 API: three-day auto-approval, trace policy version/facts/matched rule, four-day
  manager routing, veto reverses the absence and restores the balance, idempotent replay.
- AC-03 API: seeded 2026-07-22 coverage conflict routes with three ranked alternatives; the
  manager inbox exposes the same ranking/dates; alternative 2 materializes the selected
  range and rank.
- AC-13 API: Easter holidays excluded from the charge/balance; a range starting on a holiday;
  local hram plus a transferred working Saturday reflected in `request.working_days`.
- AC-16 API: split 14+14/13+15 accepted and 10+10 rejected; unpaid 120 routed / 121 rejected;
  maternity 126 routed / 127 rejected with the seeded certificate; time-off 8h policy-only
  auto-approval and quota consumption; annual balance consumption after approval.
- T16a accrual gate: 5/6-month boundary and per-year ledger cap are covered by
  `tests/integration/test_request_workflow.py::test_first_year_accrual_gate_is_enforced_at_the_api_boundary`
  (also acceptance-marked) and the accrual unit tests.

## 3. Tests

| Command | Result |
|---|---|
| `make test-acceptance` | **162 passed** (d2a local run) |
| `PYTEST_ADDOPTS="tests/acceptance/test_ac02_leave_auto_approve.py" make test-acceptance` | **11 passed** |
| `PYTEST_ADDOPTS="tests/acceptance/test_ac03_leave_conflict.py" make test-acceptance` | **8 passed** |
| `PYTEST_ADDOPTS="tests/acceptance/test_ac13_holidays.py" make test-acceptance` | **10 passed** |
| `PYTEST_ADDOPTS="tests/acceptance/test_ac16_leave_validity.py" make test-acceptance` | **27 passed** |
| `make test-integration` | **338 passed, 1 skipped** (skip: no `TEST_DATABASE_URL`) |
| `make test-unit` | **1201 passed** |
| `make coverage` | CI job on PR #118: **pass**. The local full run was attempted but did not complete (an interrupted run left partial 78% data); no local percentage is claimed. |
| `make lint`, `make type`, `make test-quality`, `make spec`, `make i18n` | pass |

CI on PRs #114 and #118: `lint`, `type`, `unit`, `integration`, `acceptance`, `coverage`,
`spec-lint`, `i18n-lint`, `security`, `e2e` — pass; `image` skipping.

## 4. Security and privacy

- Demo login + CSRF only; API mutations use `X-CSRF-Token` and `Idempotency-Key`.
- Synthetic seed data only; no names, e-mail, CV, medical details or document content are
  logged or asserted. The maternity document is a seeded synthetic artifact.
- Authorization stays server-side: manager decisions are routed/SoD-checked; the employee
  cannot read another employee's trace.
- No Telemetry, CDN or outbound call.

## 5. Data and migrations

n/a — no schema change. `accrual_rules`, `leave_balances`, `requests`, `absences` and
`decision_traces` are consumed as-is; seed `2.x` unchanged. The T16a read port is the only
persistence-facing code change in this feature and has an integration test for effective
dating and the inactive 2028 fixture.

## 6. Architecture and code quality

- Domain rules remain in the policy/validity/accrual calculators; the API uses the existing
  `SubmitLeaveRequest`/`DecideRequest` use cases and the `RequestReadModel`.
- The T16a accrual read port is a single SQL query; no N+1 and no rule duplicated in SQL.
- The T16b acceptance helper (`tests/acceptance/request_api.py`) reuses the real app factory,
  seed and `FixedClock`; no production abstraction was added.
- `make lint`, `make type`, `make test-quality` pass.

## 7. Reliability and observability

- Idempotent submission and veto/approval transitions are covered at the API.
- Balance reserve/consume/restore and absence cancellation are asserted.
- `DecisionTrace`, `Event` and audit rows are produced by the existing use case; the trace
  endpoint exposes the policy version, facts hash and matched rules.
- No retry/timeout/circuit-breaker surface is touched; no outbox change.

## 8. Performance

n/a — no new hot path; the acceptance helper uses the seeded test database and the T16a read
port is one indexed query. No EXPLAIN evidence is required for a test-only rebinding.

## 9. i18n and accessibility

n/a — no user-facing string or UI change. Existing i18n lint is green.

## 10. Operations and rollback

- `CHANGELOG.md` `Unreleased → Changed` records the API evidence and the conditional-note
  removal; SPEC_VERSION `1.8.10`.
- Rollback: revert the T16b d1/d2 commits; the API and production code are not modified, so
  there is no runtime state to undo. The conditional notes would need to be restored together
  with the revert.
- No migration, backup or data rollback.

## Findings

| Severity | Finding | Disposition |
|---|---|---|
| resolved | The AC-02/03/13/16 acceptance files were domain-level. | Rebound to the request API in T16b d1/d2; non-serialised assertions kept at the domain boundary. |
| resolved | The hram/transfer scenario needs a calendar fixture that the production 2026 calendar intentionally lacks. | API scenario monkeypatches only the calendar adapter; the request still runs through the API. |
| minor | Maternity classification subtypes are not exposed by the request API. | Classification remains domain-only; the API covers the standard 126-day entitlement and the over-entitlement rejection. |
| decision | T16 did not fit one 400-line PR. | Split into T16a (accrual), T16b d1 (AC-02/03), T16b d2/d2b (AC-13/16 + this checkpoint); D-56/ROADMAP record it. |

## Verdict

T04/T05/T06 API evidence is **green** for AC-02/AC-03/AC-13/AC-16; the conditional completion
notes are removed. No blocker or major finding remains.
