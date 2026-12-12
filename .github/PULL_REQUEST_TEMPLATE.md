## Task and acceptance

- Task: `T`
- AC: `AC-`
- Feature file: `specs/features/AC-`
- Spec references:

## What and why

Describe the change in two or three sentences. Explain why it belongs to this task and
which acceptance criterion it makes true.

## Test evidence

- Red test command and the key failure line:
- Green test command and result:
- Domain branch coverage:
- Overall branch coverage:
- Changed-line coverage:
- Acceptance scenarios passed:
- E2E evidence, if UI changed:

## Checkpoint

Generated with `make checkpoint BASE=origin/main SCOPE=task`.

- Scope and level (L0–L3, why):
- Criteria covered (spec, correctness, tests, security, data, architecture, reliability,
  observability, performance, i18n, ops):
- Findings and decisions (blocker / major / minor / decision needed):
- Residual risk and follow-up task ids:

## Risk and rollback

- Risk:
- Rollback:
- Data migration, if any:
- Feature flag or configuration, if any:

## UI screenshots

Add before/after screenshots from the seeded demo for any user-visible change.

## Definition of Done

- [ ] The task references an existing AC and the matching Gherkin scenario.
- [ ] Tests were written first; the red evidence is included above.
- [ ] Domain branch coverage is at least 90%, overall at least 80%, changed lines at least 85%.
- [ ] All AC-01 through AC-16 scenarios still pass; no scenario was skipped.
- [ ] `ruff format --check`, `ruff check`, `mypy`, and `lint-imports` pass.
- [ ] `python3 tools/spec_lint.py` and the i18n lint pass.
- [ ] gitleaks, bandit, semgrep, trivy, and pip-audit pass.
- [ ] New user-facing strings exist in `ru`, `ro`, and `en`; glossary terms are exact.
- [ ] A migration exists with a single Alembic head and a migration test, if the schema changed.
- [ ] Every decision writes a `DecisionTrace`; every state change writes an `Event` and audit entry.
- [ ] Mutations are idempotent; external calls have timeouts, retry classification, and a fallback.
- [ ] The offline path still works with `OFFLINE=1` and no LLM key.
- [ ] Observability fields, metrics, and health checks are updated when a new surface was added.
- [ ] `CHANGELOG.md` has an `Unreleased` entry for a user-visible or normative change.
- [ ] Normative docs and the spec patch are in this PR; no silent drift.
- [ ] No secret, `.env` file, personal data, debug print, or unresolved placeholder remains.
- [ ] The PR is at most 400 changed lines, excluding the lockfile, OpenAPI snapshot, and SBOM.
- [ ] A checkpoint was run at the required depth; blockers are fixed and majors have an owner/date.

## Reviewer notes

State the risky parts, the parts that need a human decision, and any intentional exception.
