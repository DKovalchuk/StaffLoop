# Specification flow (StaffLoop)

Status: normative engineering guide. `SPEC/` is the source of truth; this document defines
how the package moves from specification to verified code.

## 1. Artifact hierarchy

| Layer | Artifact | Normative for |
|---|---|---|
| Product | `SPEC/01_PRD.yaml`, `docs/PROJECT.md` | scope, personas, Tier-0/Tier-1, KPIs |
| Domain | `SPEC/02_DOMAIN.yaml` | entities, fields, statuses, invariants, events |
| Policy | `SPEC/03_POLICIES.yaml`, `config/policies/` | legal defaults, facts, rules, routing |
| Contracts | `SPEC/04_API.yaml`, `SPEC/12_AGENT_TOOLS.yaml` | routes, schemas, errors, tool contracts |
| UX | `SPEC/05_UI.md`, `SPEC/07_I18N.yaml` | pages, states, keys, locales, glossary |
| Data | `SPEC/11_DATA_MODEL.sql`, `SPEC/06_SEED.yaml` | DDL, constraints, synthetic data |
| Engineering | `docs/engineering/*`, ADRs, `docs/DECISIONS.md` | architecture, quality, delivery |
| Acceptance | `SPEC/10_ACCEPTANCE.md`, `specs/features/AC-*.feature` | observable behaviour |
| Plan | `SPEC/09_TASKS.yaml`, `docs/ROADMAP.md` | task order, dependencies, DoD |
| Verification | `SPEC/18_TEST_PLAN.md`, `tests/` (Phase 1) | test layers, data, gates |

If two artifacts conflict, the order is: `SPEC/00_INDEX.md`, the specific `SPEC/` artifact,
an ADR, this document, code. A conflict is a defect to fix, not a choice to make silently.

## 2. The five-stage flow

### 2.1 Specify

**Input:** approved product scope and legal sources.
**Output:** normative `SPEC/` artifacts, AC-01 through AC-16, feature files.

Entry criteria: the problem, personas, roles, lifecycle, legal ground truth, and
out-of-scope list are agreed. Exit criteria:

- Every entity, status, route, tool, role, and legal default is named exactly once and
  cross-referenced.
- Every AC has an observable criterion and at least one Gherkin scenario.
- Every legal default has a citation or `verify: true` with a source note.
- `python3 tools/spec_lint.py` passes.
- No application code, Dockerfile, workflow, migration, or test step definition exists.

### 2.2 Plan

**Input:** accepted specification.
**Output:** architecture decisions, task decomposition, risk list, quality plan.

Entry criteria: `SPEC/02_DOMAIN.yaml`, `SPEC/03_POLICIES.yaml`, `SPEC/04_API.yaml`,
`SPEC/11_DATA_MODEL.sql`, and `SPEC/18_TEST_PLAN.md` exist.
Exit criteria:

- Each task T01 through T15 has an ID, dependencies, estimate, AC references, owned files,
  and DoD.
- Cross-context dependencies are explicit; no task assumes another task's internals.
- Tier-0 versus Tier-1 is unambiguous.
- Each task has a test approach and, where needed, golden vectors.
- ADRs exist for architecture-shaping choices.

### 2.3 Tasks

**Input:** plan and specification.
**Output:** task briefs, one branch per task, acceptance tests in red.

A task brief contains:

1. Task ID, title, one-paragraph goal.
2. AC IDs and feature files.
3. Normative inputs (files and sections).
4. Files the agent may create or edit; files it must not touch.
5. Required tests and evidence.
6. Data/migration/i18n/security impact.
7. Definition of Done, including coverage and offline behaviour.
8. Out-of-scope list and open questions.

Entry criteria: DoR in [`RULES.md`](RULES.md). Exit criteria: the failing acceptance test
exists, the branch is created, and the implementation plan is written in the PR draft.

### 2.4 Implement

**Input:** task brief and red test.
**Output:** code, tests, migration, translations, changelog, docs.

Rules: one task, one branch, one PR; tests-first; invariants in aggregates; no scope creep;
no spec drift; every mutation idempotent; every decision traceable; offline path preserved.
The implementation is complete only when the DoD in `RULES.md` is met.

### 2.5 Verify

**Input:** PR with implementation and evidence.
**Output:** green required checks, reviewer-agent findings, human decision, merged commit.

Verification levels:

1. **Spec lint:** cross-references, required artifacts, feature presence, canonical names.
2. **Unit:** domain invariants and calculators.
3. **Integration:** Postgres, repositories, mappers, outbox, idempotency, circuit breaker.
4. **Acceptance:** pytest-bdd scenarios bound to the application/API.
5. **Contract:** OpenAPI snapshot, agent-tool JSON schemas, DOCX field maps.
6. **E2E:** Playwright against the seeded compose stack.
7. **Non-functional:** coverage, security scans, i18n lint, offline smoke, prod smoke.

A merge is allowed only when the required checks in
[`CI_CD.md`](CI_CD.md) are green, the branch is up to date, conversations are resolved, and
the human owner approves.

## 3. Gherkin conventions

- One feature file per AC, for example `specs/features/AC-02-leave-auto-approve.feature`.
- The `Feature:` line starts with the AC ID: `Feature: AC-02 Leave auto-approve`.
- At least one `Scenario:` per feature. Every scenario has `Given`, `When`, `Then`; use `And`
  for continuation. Scenarios are independent and can run in any order.
- English only. Use the ubiquitous language from `SPEC/02_DOMAIN.yaml`: request, approval,
  absence, balance, employee, candidate, offer, offboarding case, decision trace.
- No UI selectors, CSS classes, field ids, button labels, or click steps. Express the
  intent: "the employee submits annual leave", not "the user clicks Submit".
- API routes, tool names, statuses, and role names may be named exactly; SQL tables and
  ORM details are not acceptance language.
- Use concrete dates and counts, or refer to a named fixture. Prefer the fixed virtual
  clock over relative phrases.
- No implementation detail: no class names, no method names, no database assertions.
- No step definitions, fixtures, or code in `.feature` files. Step definitions live in
  `tests/acceptance/steps/` in Phase 1.
- Data tables are allowed for compact examples. `Scenario Outline` is allowed when the same
  behaviour is exercised by several rows; each row counts as a scenario.
- Legal edge cases are explicit: holidays, Easter, split caps, effective dates, six-month
  eligibility, 14-day split minimum, 120-day unpaid cap, 126/140/182 maternity.
- A scenario that cannot be observed at the application/API boundary is not an acceptance
  scenario; move it to unit or integration tests.

## 4. Feature inventory and traceability

| AC | Feature file | Scenario focus | Tasks (per `SPEC/10_ACCEPTANCE.md`) |
|---|---|---|---|
| AC-01 | `AC-01-hire.feature` | requisition to employee, blind scorecards, offer acceptance | T08, T10, T14 |
| AC-02 | `AC-02-leave-auto-approve.feature` | auto-approval, threshold, idempotent submission | T04, T05, T06, T07, T14 |
| AC-03 | `AC-03-leave-conflict.feature` | manager routing, three ranked alternatives, determinism | T04, T05, T06, T07, T14 |
| AC-04 | `AC-04-sick.feature` | no approval, split, coverage alert, payroll row | T06, T10, T14 |
| AC-05 | `AC-05-offboarding.feature` | notice, compensation, checklist, revocation, probation fail | T09, T10, T14 |
| AC-06 | `AC-06-hr-disabled.feature` | delegation, disabled HR account, all flows | T03, T07, T09, T14 |
| AC-07 | `AC-07-offline.feature` | `OFFLINE=1`, no LLM keys, degradation, guard | T11, T13, T14 |
| AC-08 | `AC-08-i18n.feature` | ru/ro/en, plurals, glossary, fallback | T07, T12, T14 |
| AC-09 | `AC-09-rbac.feature` | RBAC, SoD, subtree, fallback chain | T03, T06, T14 |
| AC-10 | `AC-10-audit-replay.feature` | replay, policy version, hash chain, tamper | T02, T05, T14 |
| AC-11 | `AC-11-documents.feature` | DOCX locales, SHA-256, dossier ZIP, immutability | T10, T14 |
| AC-12 | `AC-12-agent-tools.feature` | two-phase, scopes, idempotency, re-validation | T11, T14 |
| AC-13 | `AC-13-holidays.feature` | calendar days, holidays, Easter, transfers | T04, T14 |
| AC-14 | `AC-14-sick-cap.feature` | 5 per episode, 15 per year, CNAS, year boundary | T06, T14 |
| AC-15 | `AC-15-policy-version.feature` | 2026/2028 versions, boundary, immutability | T05, T14 |
| AC-16 | `AC-16-leave-validity.feature` | six months, 14-day split, 120 unpaid, maternity variants | T02, T04, T05, T14 |

The normative acceptance text is `SPEC/10_ACCEPTANCE.md`; the task plan is
`SPEC/09_TASKS.yaml`. The task column mirrors the traceability table in
`SPEC/10_ACCEPTANCE.md`; T14 is the integration/verification task and appears for every AC.
This table is the engineering cross-reference that CI and reviewers use. A change to an AC
updates all three: acceptance text, feature, and task mapping.

Traceability chain:

```text
AC-XX -> .feature scenario -> acceptance test ID -> task TXX -> PR -> merge commit
      -> final verification record
```

The acceptance test name contains the AC ID, for example
`test_ac_02_three_day_leave_is_auto_approved`. The PR body names the AC IDs and the feature
files. The merged commit message names the task ID. `tools/spec_lint.py` verifies that every
AC-01 through AC-16 has exactly one feature file and at least one scenario.

## 5. pytest-bdd binding

- Features live in `specs/features/` and are read from there; they are not copied into
  `tests/`.
- `tests/acceptance/conftest.py` sets the feature base directory and registers the
  scenarios. Step definitions live in `tests/acceptance/steps/`, grouped by context
  (`common_steps.py`, `absences_steps.py`, `hiring_steps.py`, `offboarding_steps.py`,
  `security_steps.py`, `documents_steps.py`).
- Steps call the application layer or the HTTP API through a test client. They do not call
  domain objects directly when the scenario describes an external action.
- Fixtures provide: the seeded database, the virtual clock, an authenticated client per
  role, an agent token, and a fake LLM adapter in offline mode.
- Each scenario runs in a transaction or an isolated schema; no scenario depends on
  another. The demo seed is re-applied per worker, not per scenario, and mutations are
  rolled back.
- Markers: `@pytest.mark.acceptance`; the CI job runs `-m acceptance`. The `e2e` marker is
  reserved for Playwright and never used on BDD scenarios.
- A step that is reused in three or more features moves to `common_steps.py`; a step that
  names a route or tool keeps that exact name.
- Assertions are on observable outcomes: status, balance, absence, approval, trace, event,
  audit entry, generated document metadata, HTTP problem code. Not on private fields.
- Every scenario must fail for the right reason before implementation. CI runs the whole
  acceptance suite; a new scenario cannot be skipped or xfailed without a linked issue and
  lead approval.

## 6. Spec changes

A spec change is any edit under `SPEC/`, any `.feature` change, or any normative change to
`docs/engineering/*`. The process is:

1. Raise the change in the PR (or a separate spec PR when the change is large).
2. Identify affected AC IDs, routes, tools, entities, tables, legal defaults, i18n keys, and
   tasks.
3. Patch the normative artifact and the matching feature in the same PR.
4. Add or update the task mapping in `SPEC/09_TASKS.yaml`.
5. Bump `SPEC_VERSION` in `SPEC/00_INDEX.md`: patch for clarification, minor for additive
   content, major for a breaking change.
6. Record an architectural decision in `docs/adr/` and `docs/DECISIONS.md` when the change
   affects architecture, scope, legal interpretation, or delivery.
7. Run `python3 tools/spec_lint.py`; update the lint rules only with lead approval.
8. If code already exists, update it in the same PR; never leave the repository in a state
   where code and specification disagree.

Prohibited: editing a feature to match a bug, deleting a scenario to pass CI, changing a
threshold to avoid tests, renaming a canonical entity/status/route without a spec patch.

## 7. Spec lint

`python3 tools/spec_lint.py` is a required check. It verifies:

- required files exist (`SPEC/00` through `SPEC/19`, engineering docs, governance files);
- every `.yml`/`.yaml` parses, including issue templates;
- every AC-01 through AC-16 has a feature, at least one scenario, and Given/When/Then;
- every feature maps to a task and every task references known AC IDs;
- canonical tables appear in `SPEC/11_DATA_MODEL.sql`;
- canonical routes appear in `SPEC/04_API.yaml`;
- agent tools and RBAC roles match the canonical lists;
- the i18n glossary has at least 30 terms and all three locales;
- legal defaults carry a source or `verify: true`;
- no application code, `Dockerfile`, `compose*.yml`, workflow, or migration exists in
  Phase 0;
- `.gitignore` covers `.env`, `.env.*`, `docs/_work/`, `docs/chat-export/`, and local caches.

Failure handling: fix the artifact, not the checker. If a checker rule is wrong, change the
checker and the specification in the same PR with lead approval, and state the reason.

## 8. Phase 0 boundary

Phase 0 writes Markdown, YAML, SQL, `.feature`, config samples, governance files, and the
lint script. It does not write `src/`, `tests/`, `pyproject.toml`, `uv.lock`, `Dockerfile`,
compose files, workflows, migrations, or a Makefile. No git or GitHub commands are run by
agents; the lead reviews and commits.

Phase 0 is complete when: every AC has a feature; features parse; issue templates parse;
the engineering docs contain the exact thresholds and commands; `spec_lint` is green; and
the lead has reviewed the package.
