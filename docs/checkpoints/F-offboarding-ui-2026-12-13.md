# Feature checkpoint — T09 offboarding frontend

- **Date:** 2026-12-13
- **Scope:** T09 P03 resignation (F-05) and P09 offboarding board/F-14, on the T07b UI shell
- **Level:** L2 (UI routes + application read models; no new migration, RBAC/ABAC delegated to
  the existing offboarding use cases)
- **Branch:** `feat/T09-ui-offboarding` (stacked on `feat/T07b-workspace-experience`)

## Coverage

- P03: resignation form, server-computed notice/last working day/compensation result,
  read-only seven-day withdrawal window, active-case state instead of a duplicate form.
- P09: case list with status filter, timeline, notice/compensation facts, checklist grouped
  by owner with due dates/overdue flags, F-14 task completion, personal task-owner view
  (`D-54`), empty/error/stale-version states.
- Navigation/actions: HR desk and cabinet quick action link to the real pages; no mock
  offboarding button remains.

## Evidence

- Red: the first UI test run failed at `agent_token.prefix.mismatch` in the date-X fixture
  after T11a landed; the P09 first render also exposed missing display-name lookups.
- Green:
  - `uv run pytest tests/integration/test_offboarding_ui.py -q` → 10 passed.
  - `uv run pytest tests/integration/test_web_ui.py tests/integration/test_offboarding_ui.py -q`
    → 64 passed before the final validation cases were added.
  - `diff-cover` against T07b → **91%** (305 changed lines, 25 missing).
  - `ruff`, `mypy`, `lint-imports`, `i18n-lint`, `spec_lint` green.
- UI screenshots: attached to the PR; no real personal data (seeded synthetic personas only).

## Findings

- **Decision:** `D-54` extends P09 to an assigned task owner in a scoped, compensation-free
  mode; this closes the F-14 gap for manager/accountant owners without widening the HR board.
- **Minor / owned by T14:** browser-level Playwright coverage for the new P03/P09 flows is
  left to the UI e2e pack; the integration tests exercise the same HTML forms and HTMX paths.
- **Minor / owned by T10:** document/signature upload is represented by an evidence kind and
  an optional document UUID; real files arrive with T10 documents.
- No blockers, majors, secrets, or PII.

## Rollback

Revert the UI slice; it adds no schema or migration. The underlying T09 API/scheduler remains
unchanged, so reverting the frontend leaves the backend flows operational.
