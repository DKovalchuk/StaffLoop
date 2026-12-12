# Checkpoints and self-analysis (StaffLoop)

Status: normative for Phase 1 and later. Companion to [`RULES.md`](RULES.md),
[`TEST_QUALITY.md`](TEST_QUALITY.md), and [`PATTERNS.md`](PATTERNS.md).

A checkpoint is a structured verification and analysis after a significant step. It is not a
retrospective and not a status update: it produces evidence, findings, and decisions.

## 1. When a checkpoint is required

Run a checkpoint:

- after every **task slice** before opening or updating a PR (T02a, T02b, …);
- after every **completed task**, before merge;
- at the end of every **feature** (a group of tasks that makes an AC or a product flow true);
- before a **release/tag** and after a rollback or incident;
- after any change to security, authentication, permissions, migrations, money/balance, policy,
  outbox/idempotency, CI, or the production harness — regardless of size.

A one-line docs or typo fix does not need a full checkpoint; it still needs the gates. If you
are unsure whether a change is significant, treat it as significant.

## 2. Scope

| Scope | Covers | Minimum evidence |
|---|---|---|
| `task` | the diff of one task/slice and the areas it touches | gates, changed-line analysis, touched AC |
| `feature` | all tasks that implement one AC/flow, end to end | all feature AC scenarios, e2e path, cross-task consistency, docs/demo, rollback |
| `release` | the whole product state for a version | `make verify-full`, prod harness, backup/restore, SBOM/image, AGENT_RUN, security review |

A task checkpoint never re-reviews the whole product. It reviews the task and the parts of the
feature that the change could have broken. A feature checkpoint covers the whole flow and its
interactions; a release checkpoint covers the whole delivery.

## 3. Depth: L0–L3

Depth depends on **impact × complexity × size × scope**, not on the number of files alone.

| Level | Use for | Minimum dimensions | Time box |
|---|---|---|---|
| **L0 Quick** | docs, comments, tests-only, formatting | spec/docs, code quality, links | ≤ 10 min |
| **L1 Standard** | normal domain/application/UI/i18n change | correctness, tests, architecture, code quality, security basics, docs | ≤ 30 min |
| **L2 Deep** | auth/session/RBAC, migrations, policy/eligibility, balances/money, outbox/idempotency, external I/O, CI/harness | L1 + data/migrations, reliability, observability, performance, i18n/a11y | ≤ 90 min |
| **L3 Critical** | release, production harness, data migration with existing data, auth core rewrite, incident | L2 + adversarial/fault injection, EXPLAIN/load evidence, rollback drill, independent review, mutation (domain) | as long as needed |

Automatic escalation:

- any change under `auth`, `session`, `password`, `rbac`, `permission`, `delegation`, `crypto`,
  `migrations/`, `policy`, `balance`, `money`, `payroll`, `outbox`, `idempotency`, `.github/workflows`,
  `Dockerfile`, `compose*.yaml` → at least **L2**;
- more than 400 changed lines or 20 files → **+1 level**;
- `feature` scope → **+1 level**; `release` scope → **L3**;
- a failed gate, a security finding, or data loss risk → **L3** until resolved.

`tools/checkpoint.py` computes the level and prints the required dimensions.

## 4. Analysis dimensions

Every dimension has a question and an evidence artifact. The level decides which are mandatory;
the risk decides which are adversarial.

| # | Dimension | Question | Evidence |
|---|---|---|---|
| 1 | **Spec & acceptance** | Does the change match the AC/feature/spec, with no silent drift? | AC ids, feature scenarios, diff against `SPEC/` |
| 2 | **Correctness & edges** | Are happy, negative, boundary, and state-transition cases right? | test matrix, failing-before/green-after |
| 3 | **Tests** | Would the tests catch the regression? Is the matrix filled? | `make verify`, coverage, mutation (L3) |
| 4 | **Security & privacy** | Authn/authz, secrets, PII, injection, CSRF, upload, supply chain? | bandit, pip-audit, gitleaks, review notes |
| 5 | **Data & migrations** | Single head, backfill, downgrade, constraints, indexes, lock timeout? | migration test, `alembic heads`, EXPLAIN |
| 6 | **Architecture** | Dependency rule, aggregate invariants, ports, no business logic in DB/router? | `lint-imports`, architecture tests, diff review |
| 7 | **Code quality** | Names, duplication, dead code, complexity, error handling? | ruff, mypy, review |
| 8 | **Reliability** | Idempotency, retry classification, timeout, circuit breaker, optimistic lock, outbox? | tests, fault injection, config review |
| 9 | **Observability** | Logs/metrics/health/audit, no PII, traceability? | log fields, metrics, `/healthz`, audit |
| 10 | **Performance** | N+1, index use, payload size, query plans, p95 budget? | `EXPLAIN (ANALYZE, BUFFERS)`, seed timings |
| 11 | **i18n & accessibility** | ru/ro/en, fallback, plurals, glossary, labels, a11y? | `make i18n`, locale tests, UI review |
| 12 | **Operations & docs** | Changelog, runbook, config, rollback, feature flag? | docs diff, runbook link |
| 13 | **Supply chain** | Licence, pinned lockfile, SBOM, scans? | `uv.lock`, SBOM, pip-audit |

Not every dimension applies. Mark `n/a` with a reason; a silent omission is a finding.

## 5. Severity and decisions

| Severity | Examples | Action |
|---|---|---|
| **Blocker** | secret/PII leak, auth bypass, data loss, broken AC, red gate, editing a merged migration, business rule in DB | Fix before merge. No acceptance without the lead; no workaround that hides it. |
| **Major** | missing negative/boundary test, missing audit/event, N+1 on a hot path, no idempotency, missing rollback, unhandled error path | Fix in this task if ≤ 1 day; otherwise create a task with owner/date and obtain lead acceptance. Record the risk. |
| **Minor** | naming, small duplication, docs gap, low-impact index, test readability | Fix opportunistically or add to backlog. Record it; do not silently drop it. |
| **Decision needed** | product/legal/trade-off, two valid options | Present 2–3 options with impact and a recommendation; the lead chooses. |

Rules:

- A blocker cannot be accepted by an agent; only the lead can accept a documented exception,
  and only for a non-security, non-data-loss item.
- A major without a task/owner/date is not "accepted"; it is unresolved.
- A finding is closed only with evidence (test, command, link, or decision).
- The checkpoint report lists every finding, including ones fixed during the checkpoint.

## 6. Procedure

1. **Generate** the checklist: `make checkpoint BASE=main SCOPE=task` (or `feature`/`release`).
2. **Run the gates** for the level: `make verify`; add integration/e2e/security/prod smoke as
   the level requires.
3. **Inspect** the diff and the touched areas against the dimensions. Use the tool's questions;
   do not answer from memory.
4. **Record** findings and decisions in the PR section or `docs/checkpoints/` file.
5. **Act**: fix blockers/majors now, or create tasks with owner/date; then re-run the gates.
6. **Report** the checkpoint result in the PR: level, dimensions, findings, decisions, evidence.

## 7. Evidence requirements

The checkpoint record contains:

- scope, level, and why (areas, size, escalation);
- commands and results (not "passed" without output);
- coverage numbers and the test matrix summary;
- findings by severity and their disposition;
- security/PII confirmation;
- migration/index evidence when data changed;
- performance evidence when a hot path changed;
- rollback statement;
- anything not checked and why.

## 8. Feature checkpoint

A feature checkpoint is end-to-end, not a sum of task checkpoints:

- every AC scenario for the feature passes, plus adjacent ACs that share data or permissions;
- the demo path (offline, role switcher, seeded data) works;
- cross-task consistency: events/audit/idempotency/statuses across the flow;
- all three locales and the documents touched by the flow;
- the feature's docs/changelog and the demo script are still true;
- rollback/disable path for the feature;
- no orphaned TODO, placeholder, or dead flag;
- performance of the main flow on seeded data;
- a short "what would break if this feature were removed" note.

Store the feature checkpoint in `docs/checkpoints/F-<feature>-<date>.md`.

## 9. Release checkpoint

- `make verify-full` from a clean checkout;
- `compose.prod` migrate/seed/smoke, backup/restore drill;
- image digest, SBOM, dependency audit, gitleaks;
- migrations from the previous release schema, single head;
- rollback procedure tested on the harness;
- README/AGENT_RUN/SECURITY/demo video links current;
- open findings: none blocker, no major without acceptance.

Store the release checkpoint in `docs/checkpoints/R-<version>-<date>.md`.

## 10. Anti-patterns

- A checklist filled with "ok" and no commands/results.
- Re-running only the tests that touch the diff and calling it a feature checkpoint.
- Accepting a major finding to keep the demo timeline; record the risk and owner instead.
- Using coverage percentage as the only test evidence.
- Skipping the checkpoint because "the change is small" when it touches auth, money, policy,
  migrations, or CI.
- Fixing a finding without a test that would catch it next time.
- Hiding a decision in a commit message instead of the checkpoint report.

## 11. Tooling and skills

| Tool | Purpose |
|---|---|
| `tools/checkpoint.py` | classify the diff, choose L0–L3, print the required dimensions/commands |
| `make checkpoint` | wrapper for the current branch |
| [`docs/agents/skills/checkpoint.md`](../agents/skills/checkpoint.md) | step-by-step agent procedure |
| [`docs/checkpoints/README.md`](../checkpoints/README.md) | storage and naming for feature/release reports |
| `.github/PULL_REQUEST_TEMPLATE.md` | task checkpoint section |

The tool is advisory: it computes areas/level and prints the checklist. The analysis and the
decisions are the agent's responsibility and are reviewed by the reviewer and the lead.
