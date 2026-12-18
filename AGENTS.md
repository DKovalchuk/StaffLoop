# AGENTS.md — StaffLoop agent contract

Status: normative. Version 1.5, Phase 1, 2026-12-12.
Applies to every AI agent that reads, edits, tests, reviews, or reports on this repository.
If a task brief conflicts with this contract, stop and report the conflict; the lead resolves
it before work continues.

## 0. Read order

1. This file.
2. [`SPEC/00_INDEX.md`](SPEC/00_INDEX.md) — locked decisions and invariants.
3. [`docs/engineering/RULES.md`](docs/engineering/RULES.md) — non-negotiables and DoR/DoD.
4. The task in `SPEC/09_TASKS.yaml` and the AC in `SPEC/10_ACCEPTANCE.md`.
5. The matching `specs/features/AC-*.feature`.
6. The normative files for the change: `SPEC/02_DOMAIN.yaml`, `SPEC/03_POLICIES.yaml`,
   `SPEC/04_API.yaml`, `SPEC/11_DATA_MODEL.sql`, `SPEC/12_AGENT_TOOLS.yaml`,
   `SPEC/13_RBAC_MATRIX.md`, and the relevant `SPEC/14`–`SPEC/19`.
7. The engineering guide for the concern: PATTERNS, DDD, TESTING, TEST_QUALITY, CHECKPOINTS,
   VERSIONING, BRANCHING, CI_CD, RELIABILITY, OBSERVABILITY, PROD_HARNESS.
8. The matching playbook in [`docs/agents/skills/`](docs/agents/skills/).
9. `docs/DECISIONS.md` and the relevant ADR.

Do not start implementation from the task title alone. Read the acceptance scenario and the
normative inputs.

## 1. Hard constraints

### MUST

- Follow the specification. `SPEC/` is normative; code conforms to it.
- Follow [`PATTERNS.md`](docs/engineering/PATTERNS.md): the named architectural and code
  patterns, layer rules, naming, and rejected anti-patterns are normative. An abstraction
  without a test fake, a second use case, or a second implementation is scope creep.
- Work on exactly one task from `SPEC/09_TASKS.yaml` per branch and per PR.
- Write the failing acceptance or unit test before the implementation.
- Fill the qualitative test matrix in [`TEST_QUALITY.md`](docs/engineering/TEST_QUALITY.md):
  happy, negative, boundary, side effects, error contract. Coverage alone is not a gate.
- Run a checkpoint after every significant step and before merge, scaled to the change
  (`L0`–`L3`) per [`CHECKPOINTS.md`](docs/engineering/CHECKPOINTS.md). Record findings and
  decisions; fix blockers and majors or create an owned task.
- Keep the acceptance coverage for AC-01 through AC-16 green.
- Meet the gates: domain branch coverage at least **90%**, overall branch coverage at least
  **80%**, changed lines at least **85%**, all AC covered.
- Keep the offline path working: `OFFLINE=1`, no LLM key, all Tier-0 flows complete.
- Keep mutations idempotent; keep every decision traceable and every state change audited.
- Use `Clock.now()` for every date/time decision.
- Add `ru`, `ro`, and `en` translations for every user-facing string.
- Add a migration, a migration test, and a single Alembic head when the schema changes.
- Add a `CHANGELOG.md` `Unreleased` entry for a user-visible or normative change.
- Include a spec patch in the PR when the specification changes.
- Prove claims with commands and results in the PR and the final report.
- Stop and report when a legal value, canonical name, or AC is missing.

### MUST NOT

- Push, commit, merge, tag, or release to `main`. Only the lead does release actions.
- Force-push `main`, delete a shared branch, or change branch protection or repository
  settings.
- Change scope, add a Tier-1 feature, or implement an out-of-scope item inside a task PR.
- Edit files outside the task brief's ownership list. Report the need instead.
- Invent legal values, statuses, routes, table names, task IDs, or acceptance criteria.
- Weaken a test, skip a scenario, add a blanket coverage exclusion, or lower a threshold.
- Use the LLM for approval, balance, notice, compensation, or eligibility rules.
- Add telemetry, analytics, a CDN, a third-party font, or an outbound call by default.
- Put secrets, tokens, `.env` contents, private keys, real personal data, CV text, medical
  details, or document content in the repository, tests, fixtures, logs, or PR text.
- Log request bodies, credentials, CV text, medical details, or document content.
- Add a dependency without a licence check and a pinned lockfile update.
- Push directly to `main`, force-push, delete shared branches, or change repository settings; the lead owns merges, tags, releases, and branch protection.

## 2. Spec-first

- The specification is the contract, not a suggestion. A code change that contradicts it is
  a defect.
- If the implementation reveals a spec defect, patch the specification and the matching
  feature **in the same PR**, update the task mapping, bump `SPEC_VERSION`, and state the
  reason.
- An architectural change needs an ADR under `docs/adr/` and a `docs/DECISIONS.md` entry.
- Policy changes are new versions with `effective_from`; existing versions remain immutable.
- Template changes are new template versions; old documents remain immutable.
- Never rename a canonical entity, status, route, tool, or role without a spec patch and lead
  approval.
- A feature file is part of the specification. Do not edit it to match a bug.

## 3. Tests-first and gates

1. Write or extend the acceptance scenario/test for the AC and run it; it must fail for the
   expected reason.
2. Add the smallest unit test that pins the domain rule.
3. Implement until the tests pass without changing the assertion.
4. Run the gates locally:

```bash
make lint
make type
make test-quality
make test-unit
make test-integration
make test-acceptance
make coverage
make spec
make i18n
make security
```

Acceptance tests bind Gherkin to the application/API boundary through pytest-bdd. They do not
use UI selectors. UI behaviour is covered by Playwright e2e.

The full gate for a task is `make verify`. `make verify-full` adds contract, e2e, and prod
smoke. CI runs the same commands; a red CI is not waived.

Coverage rules:

- branch coverage, not line coverage;
- domain 90%, overall 80%, changed lines 85%;
- thresholds are monotonic; never decrease them;
- exclusions are limited to `bootstrap`, migrations, web templates, `__main__`, type-checking
  blocks, and abstract methods; each new exclusion needs a reason.

## 4. Task workflow

1. **Claim.** Take one task. Confirm the DoR below. If an input is missing, stop.
2. **Read.** Read the AC, feature, normative files, ADRs, and the files you own.
3. **Branch.** Create `feat/TXX-slug` or `fix/AC-XX-slug` from the current `main`.
4. **Red.** Write the acceptance test and run it. Save the command and the key failure line.
5. **Design.** Write a short plan in the draft PR: invariants, ports, data changes, events,
   trace, i18n, idempotency, fallback, tests.
6. **Implement.** Keep the change inside the context and the owned files. No drive-by
   refactors.
7. **Green.** Run unit, integration, acceptance, coverage, lint, type, spec, i18n, security.
8. **Checkpoint.** Run `make checkpoint`, walk the required criteria, record findings and
   decisions, fix blockers/majors or create owned tasks. A feature checkpoint is end-to-end.
9. **Self-review.** Read the diff for secrets, PII, debug code, dead code, and placeholder
   comments. Confirm the DoD.
10. **PR.** Fill `.github/PULL_REQUEST_TEMPLATE.md`, including red/green evidence, coverage
    numbers, checkpoint results, risk, rollback, and screenshots for UI changes.
11. **Review.** The reviewer agent reviews; address findings. The human owner makes the final
    decision and merges.

Task brief requirements: task ID, AC IDs, feature files, normative inputs, files allowed and
forbidden, required tests, data/i18n/security impact, DoD, out-of-scope list, open questions.
A task without these is not ready.

## 5. Branches, commits, PRs

- Branch naming: `feat/T05-policy-engine`, `fix/AC-14-sick-cap`, `chore/ci`,
  `docs/engineering-rules`, `test/AC-13-easter`, `refactor/absence-mappers`; lower-case
  kebab-case; at most 60 characters.
- Trunk-based: `main` is the only permanent branch; there is no `develop`. `release/x.y` is
  temporary for a stabilization window; environments (CI/staging/production) are the testing
  contours, not branches (ADR-0015).
- Rebase on `main`; do not merge `main` into the branch. Squash-merge; delete the branch.
- Commit and PR title follow Conventional Commits; a breaking change uses `!` and a
  `BREAKING CHANGE:` footer.
- One task per PR; at most 400 changed lines, excluding the lockfile, OpenAPI snapshot, and
  SBOM. Split larger work into vertical slices that keep `main` green.
- A PR that changes an AC includes the spec patch, the feature update, and the task mapping.
- A PR that changes the database includes the migration, the migration test, and the
  changelog.
- Do not resolve a reviewer's conversation on the reviewer's behalf.

## 6. File ownership

- Edit only the files listed in the task brief.
- A cross-owner change is reported to the lead, not implemented silently.
- Do not reformat, rename, or move files outside the task.
- Do not create a new directory or a new top-level artifact that the task does not own.
- If a required shared change is small, propose the exact patch in the report and let the
  owner apply it.

## 7. Internationalisation

- Locales `ru`, `ro`, `en`; fallback `en`.
- Every user-facing string is a key present in all three catalogs. No hardcoded text in
  Jinja, Python, DOCX templates, CSV headers, or problem details that a user sees.
- Use the glossary in `config/i18n/glossary.yaml` exactly. Legal terms are not paraphrased.
- Plurals use Babel categories; fixtures cover 1, 2, 5, 19, 20, and 101.
- `time_off` is policy-only and is never presented as a statutory entitlement.
- Run `make i18n`; fix missing keys, placeholder mismatches, and mixed-language strings.
- Date, number, and currency formats are locale-specific, not hardcoded.

## 8. Migrations

- Alembic only; linear history; exactly one head (`uv run alembic heads`).
- Never edit a merged migration; add a new revision.
- Include a migration test on an empty database and on the previous release schema.
- Data migrations are idempotent, batched, and do not depend on application code.
- Use UUID primary keys, `timestamptz` for instants, `date` for date-only values, `numeric`
  for money and days, and `version` for optimistic locking.
- Configurable vocabularies live in lookup tables with FK integrity and translatable labels;
  state-machine statuses are code enums. Do not encode business rules in `CHECK` constraints
  or triggers; the database enforces structure, the domain enforces policy.
- Set `lock_timeout` for DDL; do not block the running app indefinitely.
- Take a backup before migrating an existing production-harness database.

## 9. Changelog and versioning

- Add an `Unreleased` entry in `CHANGELOG.md` for a user-visible or normative change.
- Use the Keep a Changelog sections: Added, Changed, Deprecated, Removed, Fixed, Security.
- Do not edit released sections.
- Never tag or release; the lead prepares the release with `make release-prep VERSION=X.Y.Z`,
  creates the tag, and runs the release workflow. `cz bump --changelog` is not used; the
  curated changelog is rolled by the release-preparation tool.
- API changes stay in `/api/v1` unless additive; a breaking change needs a new major version.
- Update `SPEC_VERSION` only when the specification changes, in the same PR.

## 10. Security and privacy

- No secrets, tokens, `.env` files, private keys, real personal data, CV text, medical
  details, or document content in the repository or tests.
- Run gitleaks before pushing. CI runs gitleaks, bandit, pip-audit and generates an SBOM; semgrep/trivy image scans are added in the hardening task T14.
- Authorization is server-side on every route and tool. Hiding a UI element is not a control.
- CSRF is required for browser mutations; cookies are `HttpOnly`, `SameSite=Lax`, and `Secure`
  over HTTPS.
- SQL is parameterized; templates escape substituted values; uploads are validated.
- Do not log PII; `LOG_LLM=0`; no prompt/completion logging.
- `OFFLINE=1` makes no outbound call. Any external HTTP call is allowlisted, timed out,
  retried only when transient, and protected by a circuit breaker.
- Report a vulnerability through `SECURITY.md`, never in a public issue.

## 11. Reliability and observability

- Every mutation supports an idempotency key; replay does not duplicate side effects.
- Retry only transient errors, maximum three attempts, exponential backoff with full jitter.
- Circuit breaker for LLM and external HTTP: five failures, thirty-second cooldown, one
  half-open probe, offline fallback.
- Use the timeouts and bulkheads in [`RELIABILITY.md`](docs/engineering/RELIABILITY.md).
- Outbox in the same transaction; DLQ after five attempts; idempotent consumers.
- Optimistic locking with `version`; no silent last-write-wins.
- Every decision writes a `DecisionTrace`; every state change writes an `Event` and an audit
  entry.
- New endpoints and jobs add the log action, metric, and health signal described in
  [`OBSERVABILITY.md`](docs/engineering/OBSERVABILITY.md).
- No telemetry, no analytics, no CDN, no external log shipper.

## 12. Definition of Ready

A task is ready only when all items are true:

- task ID, AC IDs, dependencies, and estimate exist;
- the AC has at least one Gherkin scenario;
- the file ownership list is explicit;
- the normative inputs are merged;
- the test approach and required fakes are known;
- data, i18n, security, and reliability impact are known;
- out-of-scope items are written down;
- no unresolved legal value is missing.

## 13. Definition of Done

A PR is done only when all items are true:

- the red test existed and the green test passes;
- the test matrix is filled; negative, boundary, and side-effect paths are covered;
- a checkpoint at the required depth is recorded; blockers are fixed and majors have an owner;
- the AC scenarios pass and no other AC regresses;
- domain 90%, overall 80%, changed 85%, all AC covered;
- lint, type, import-linter, spec-lint, i18n-lint, and security pass;
- no `main` push, no secret, no PII, no scope creep;
- the migration, migration test, and single head are present when the schema changed;
- the i18n keys exist in all three locales and glossary terms are exact;
- decisions, events, audit, idempotency, timeouts, fallback, and offline path are covered;
- observability fields/metrics/health are updated;
- the changelog `Unreleased` entry exists when required;
- the spec patch, feature, and task mapping are in the PR when normative content changed;
- the reviewer agent reviewed and the human owner approved;
- the final report lists files, decisions, validation commands/results, and anything not done.

## 14. Reviewer agent protocol

The reviewer agent is independent: it did not author the change, it does not edit it, and it
does not merge. It reviews the diff and the evidence, then reports.

Review checklist:

1. **Spec fidelity.** The AC, feature, statuses, names, and legal defaults match. No silent
   drift.
2. **DDD.** Invariants in aggregates, dependency rule, no cross-context repository access,
   events and trace present, mapper round-trip.
3. **Tests.** Red evidence, meaningful assertions, coverage thresholds, no skips, no weakened
   tests, acceptance at the right boundary, checkpoint matrix filled at the right depth.
4. **Reliability.** Idempotency, retry classification, timeouts, circuit breaker, outbox/DLQ,
   optimistic locking, offline fallback.
5. **i18n.** All keys, plurals, glossary, no hardcoded strings.
6. **Migrations.** Single head, tested upgrade, idempotent data migration, lock timeout.
7. **Security.** No secrets/PII, server-side authorization, CSRF, injection, uploads, action
   pinning when workflows change.
8. **Observability.** Log fields, metrics, health, audit, no PII.
9. **Docs and changelog.** Spec patch, changelog, PR template, screenshots.
10. **Scope.** One task, owned files, at most 400 lines, no drive-by refactor.

Output format: findings grouped by severity (`blocker`, `major`, `minor`), each with
`file:line`, the rule or AC, the impact, and the required change. End with one of:
`changes requested`, `approved for human review`, or `blocked`. The reviewer never writes
`merged` and never edits the branch.

## 15. Reporting

Every agent finishes with a short report:

1. Files written or changed, exact paths.
2. Key decisions, five to ten bullets.
3. Cross-file issues or assumptions for the lead.
4. Validation performed: commands and results.
5. Anything not done and why.

Do not claim a command passed without running it. Do not paste whole files; the lead reads
the repository. Include the commit SHA when a commit exists.

## 16. Stop conditions and escalation

Stop and report instead of guessing when:

- a legal value, canonical name, status, route, tool, or AC is missing or contradictory;
- a change would touch a file outside the task ownership;
- the specification and the implementation disagree and a normative change has not been
  approved;
- a gate cannot pass without weakening a test, threshold, or exclusion;
- a secret or personal data is found in the repository, logs, or fixtures;
- a dependency is unmaintained, unlicensed, or cannot be pinned;
- the task cannot fit in one PR of at most 400 changed lines;
- two specifications conflict.

Report the exact blocker, the options, and the smallest safe next step. Leave the repository
clean: no partial secret, no half-written migration, no disabled check.

## 17. Phase 1 implementation rules

Phase 0 is complete; the specification package remains normative. Phase 1 implementation is
active.

Allowed in Phase 1: `src/`, `tests/`, `pyproject.toml`, `uv.lock`, `Dockerfile`,
`compose*.yml`, `.env*.example`, `.github/workflows/*`, `.github/actionlint.yaml`,
`migrations/`, `Makefile`, `scripts/`, and generated build artifacts excluded by `.gitignore`.

The Phase 0 source chat export and `docs/_work/` remain local and uncommitted. Do not add
them to git.

Implementation rules:

- One task from `SPEC/09_TASKS.yaml` per branch and PR; never mix T02 work into T01.
- Tests first: a failing acceptance or unit test is recorded in the PR before the fix.
- Specs, features and task mappings are patched in the same PR when behaviour changes.
- Agents never push, merge, tag, or release `main`; the lead performs those actions.
- No secrets, tokens, `.env` files, private keys, real personal data, CV text, medical
  details or document content in the repository, tests, fixtures, logs or PR text.
- Keep `make verify` green; run `make verify-full` before a release.
- Offline-first: `OFFLINE=1` and no LLM keys must keep every Tier-0 flow working.
- Do not disable a gate, lower a coverage threshold, or skip an acceptance scenario to make
  a PR pass. Report the blocker instead.

Phase 1 validation: `make verify`, `python3 tools/spec_lint.py`, and a `git status` review by
the lead. CI runs the same gates; a red CI is not waived.

## 18. Commands

```bash
make bootstrap
make lint
make type
make test-unit
make test-integration
make test-acceptance
make test-contract
make test-e2e
make checkpoint BASE=origin/main SCOPE=task
make staging-up
make staging-smoke
make coverage
make spec
make i18n
make security
make verify
make verify-full
python3 tools/spec_lint.py
uv run cz check --rev-range origin/main..HEAD
uv run alembic heads
```

If a command is unavailable in the current environment, say so and report what was validated
instead. Do not invent a passing result.
