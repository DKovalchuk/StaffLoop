# Review playbook

Normative: `AGENTS.md` §14, [`PATTERNS.md`](../../engineering/PATTERNS.md),
[`TEST_QUALITY.md`](../../engineering/TEST_QUALITY.md), [`RULES.md`](../../engineering/RULES.md).

## Author self-review before opening the PR

1. Read the full diff. Every file should be explainable by the task.
2. Run the gates and paste the actual output:

```bash
make verify
uv run pytest -m "unit or integration" -q
uv run python tools/check_test_quality.py
uv run python tools/check_clock.py
uv run alembic heads
```

3. Check secrets/PII: no `.env`, tokens, real names, emails, national ids, medical text.
4. Check scope: no drive-by refactor, no dependency without a licence/lock update.
5. Check tests: red evidence, negative/boundary cases, side effects, no skips, no weak asserts.
6. Check migrations: single head, upgrade/backfill/downgrade test, lock timeout, indexes.
7. Check i18n: three locales, glossary, no hardcoded UI string.
8. Fill the PR matrix and the risk/rollback section.

## Reviewer pass

1. **Spec fidelity** — AC, statuses, names, legal values; no silent drift.
2. **Architecture** — dependency rule, aggregate invariants, port/adapter, UoW/outbox, no
   business logic in DB/router/template.
3. **Tests** — matrix filled, assertions meaningful, deterministic, coverage consistent.
4. **Reliability** — idempotency, retry classification, timeout, circuit breaker, optimistic
   locking, offline path.
5. **Security** — authn/authz, session/CSRF, injection, uploads, secrets/PII.
6. **i18n** — keys, plurals, glossary, DB labels, DOCX locale.
7. **Migrations** — single head, backfill, downgrade, index evidence.
8. **Observability** — log fields, metrics, health, audit, no PII.
9. **Docs** — changelog, spec patch, ADR/DECISIONS when architectural, PR template.
10. **Scope** — one task, owned files, size justified, no dead code.

Output findings by severity with `file:line`, rule/AC, impact, required change. End with
`changes requested`, `approved for human review`, or `blocked`. Never `merged`.

## Blockers

- A rule in a CHECK constraint or a trigger.
- A secret/PII in the repo or logs.
- A weakened/skipped test or a lowered threshold.
- A merge with a red CI or an unexplained flaky test.
- An unapproved canonical name/status/route change.
- A migration that edits a merged revision or creates a second head.
