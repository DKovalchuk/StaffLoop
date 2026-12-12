# Engineering rules (StaffLoop)

Status: normative for Phase 1 and later. Phase 0 produces specifications only.
Normative source: [`SPEC/00_INDEX.md`](../../SPEC/00_INDEX.md). If this file and the
specification disagree, the specification wins and this file is patched in the same PR.

## 1. Non-negotiables

1. **Spec-first.** `SPEC/` is normative. Code conforms to the specification; code never
   becomes the de facto specification. A deviation needs a spec patch or an ADR.
2. **Tests-first.** Every behavioural change starts with a failing acceptance or unit test
   that references an AC ID. The red test output is recorded in the PR.
3. **One task, one branch, one PR.** A task from `SPEC/09_TASKS.yaml` maps to exactly one
   short-lived branch and one squash-merged PR.
4. **Never push to `main`.** Agents never commit, force-push, merge, tag, or release on
   `main`. Only the lead performs release actions.
5. **No scope creep.** Anything not in the task brief and its AC IDs is out of scope for the
   PR. Out-of-scope findings are reported, not implemented.
6. **No secrets.** No credentials, tokens, API keys, `.env` contents, private keys, or
   personal data in the repository, tests, fixtures, logs, or PR text.
7. **No PII in telemetry.** Synthetic data only. Logs and metrics never contain names,
   e-mails, phone numbers, CV text, medical details, or document content.
8. **Deterministic core.** Rules, balances, dates, notice, compensation, coverage, and
   eligibility are computed by deterministic code. The LLM never evaluates them.
9. **No `eval`/`exec`.** The policy engine uses a typed AST. Dynamic code execution is
   forbidden in `src/`.
10. **One clock.** All date and time access goes through `Clock.now()`; `datetime.now()`,
    `date.today()`, `time.time()`, and naive datetimes are forbidden outside the clock
    adapter and infrastructure adapters that receive an explicit instant.
11. **Offline-first.** Every Tier-0 flow works with `OFFLINE=1` and without LLM keys.
12. **Documents are immutable.** Every generated document stores its template version and
    SHA-256. Regeneration creates a new document; it never overwrites a stored file.
13. **Every decision is traceable.** Every automated or human decision writes a
    `DecisionTrace`; every state change writes an `Event`; audit entries are hash-chained.
14. **Mutations are idempotent.** Every mutating API call and every mutating agent tool
    accepts an idempotency key. Replays do not duplicate side effects.
15. **Quality gates are monotonic.** Domain branch coverage is at least 90%, overall branch
    coverage at least 80%, changed lines at least 85%, and all AC-01 through AC-16 have
    passing acceptance coverage. Thresholds never decrease.
16. **Named patterns, not slogans.** Code follows [`PATTERNS.md`](PATTERNS.md): aggregate
    methods, value objects, use cases, ports and adapters, unit of work, explicit data
    mappers, constructor injection, and the rejected-pattern list. An abstraction without a
    witness (a test fake, a second use case, a second implementation) is scope creep.
17. **Coverage is necessary, not sufficient.** Tests cover happy, negative, boundary, and
    side-effect paths, not only lines. An assertion-free test, a skipped path, or a test that
    would pass with the bug reintroduced does not satisfy the gate. See
    [`TEST_QUALITY.md`](TEST_QUALITY.md).
18. **Every significant step ends with a checkpoint.** Run the scaled verification and
    analysis in [`CHECKPOINTS.md`](CHECKPOINTS.md): scope (task/feature/release), depth
    (L0–L3), criteria, evidence, findings, and decisions. Blockers are fixed; majors have an
    owner and date; minors are recorded. A checkpoint without commands/results is invalid.

## 2. Definition of Ready (DoR)

A task may enter implementation only when all items below are true.

- Task ID, AC IDs, dependencies, and estimate exist in `SPEC/09_TASKS.yaml`.
- The task brief lists the exact files the agent may create or edit and the files it must
  not touch.
- At least one acceptance scenario exists in `specs/features/AC-*.feature` for every AC
  referenced by the task.
- The normative inputs exist and are merged: domain model, API contract, policy data,
  i18n keys, document fields, RBAC rules affected by the task.
- The test approach is known: unit and/or integration and/or acceptance, required fakes,
  golden vectors, and fixtures.
- Data impact is known: new tables, columns, constraints, indexes, migration, seed changes.
- i18n impact is known: new or changed keys for `ru`, `ro`, and `en`; plural messages list
  the required CLDR categories.
- Security impact is known: authentication, authorization, CSRF, input validation, file
  handling, external calls, audit fields.
- Out-of-scope items are written down in the task brief.
- Open legal questions are resolved as `verify: true` configuration with a source, or
  escalated to the lead before implementation.

## 3. Definition of Done (DoD)

A PR is done only when all items below are true.

- Every acceptance scenario for the task's AC IDs passes, and no previously passing AC
  scenario regresses.
- New tests were added: unit for domain logic, integration for persistence/outbox/
  idempotency when touched, acceptance for the AC. UI changes include Playwright coverage.
- The qualitative test matrix in [`TEST_QUALITY.md`](TEST_QUALITY.md) is filled for the
  changed behaviour: happy, negative, boundary, side effects, error contract. A test that
  only executes a line without asserting the behaviour is not accepted.
- A checkpoint at the required depth is recorded in the PR; findings are fixed or owned, and
  the evidence is in [`CHECKPOINTS.md`](CHECKPOINTS.md) format.
- Coverage gates pass: domain branch 90%, overall branch 80%, changed lines 85%, all AC
  covered. No threshold was lowered.
- `ruff format --check`, `ruff check`, `mypy` (strict for `domain` and `application`),
  `lint-imports`, `spec_lint`, `i18n-lint`, and the security scans pass.
- Import-linter confirms the dependency rule: `domain` imports only the standard library;
  `application` does not import `infrastructure`, `interfaces`, or `bootstrap`;
  `infrastructure` does not import `interfaces`; cross-context imports go through ports or
  domain events.
- Database changes ship with an Alembic revision, a single head, and a migration test.
  Data migrations are idempotent.
- All user-facing strings are translation keys present in `ru`, `ro`, and `en`; legal terms
  match `config/i18n/glossary.yaml`; no mixed-language output.
- Every automated decision has a `DecisionTrace` with facts, matched rules, policy version,
  outcome, and explanation. Every state change emits an `Event`; the audit chain is updated.
- Every new mutation has an idempotency contract and tests for replay, key reuse with a
  different payload, and (for agent tools) two-phase confirmation.
- External calls have explicit connect/read/LLM timeouts, retry classification, and a
  circuit-breaker/fallback path. The offline path is tested.
- New log fields, metrics, and health checks are added when the change introduces a new
  operation or component.
- `CHANGELOG.md` has an `Unreleased` entry when the change is user-visible or normative.
- Normative documentation is updated in the same PR; a spec patch is included instead of a
  silent drift.
- The PR template is complete: task, AC, what/why, test evidence, risk, rollback, UI
  screenshots for UI changes, and the DoD checklist.
- The reviewer agent has reviewed the PR and the human owner made the final decision.
- No unresolved placeholder comments, debug prints, dead code, or commented-out code.
- No secret, token, `.env` file, or personal data is present; the security job is green.

## 4. Tests-first and PR evidence

1. Write or extend the acceptance test first and show it failing for the expected reason.
2. Add the smallest domain/application test that pins the behaviour.
3. Implement until the red test is green without weakening the assertion.
4. Record in the PR:
   - the failing-test command and the key failure line;
   - the passing-test command and the counts;
   - the coverage summary for `domain`, overall, and changed lines;
   - for UI changes, before/after screenshots from the seeded demo.
5. A test that was never red is suspect. If the behaviour already existed, prove it with a
   characterisation test and say so in the PR.

## 5. Pull request rules

- PR title follows Conventional Commits, for example `feat(absences): auto-approve short leave`.
- PR body uses `.github/PULL_REQUEST_TEMPLATE.md`.
- Size: at most 400 changed lines, excluding `uv.lock`, `openapi.v1.json`, and generated
  SBOM files. Target review time is at most one day.
- One task per PR. A drive-by refactor or unrelated fix is split into its own PR.
- The branch is rebased on `main` before merge; the merge is a squash; the branch is deleted.
- Do not mix behaviour changes with pure formatting in the same PR.
- Do not disable a check to make a PR pass. Fix the cause or report a blocker.
- A red CI is not "known flaky" without a quarantine issue and the flaky-test label.
- Breaking changes are called out in the title with `!` and in the `BREAKING CHANGE:` footer.

## 6. Agent rules

- Read `AGENTS.md`, the task brief, `SPEC/00_INDEX.md`, and every normative file referenced
  by the task before editing.
- Edit only the files listed in the task brief. Report cross-owner edits to the lead instead
  of making them.
- Do not run `git add`, `git commit`, `git push`, `gh`, tag, release, or branch-protection
  commands in Phase 0. In Phase 1, push only the task branch; never push to `main`.
- Do not invent legal values, routes, statuses, entity names, task IDs, or acceptance
  criteria. If a value is missing, stop and report the gap.
- Do not change a specification to match code. Change code to match the specification, or
  patch the specification explicitly with lead approval.
- Do not add dependencies that are not required by the task. Every new dependency needs a
  licence check, a pinned version in `uv.lock`, and a mention in the PR.
- Do not use the network in tests. Fake the LLM and every external HTTP dependency.
- Do not weaken tests, skip markers, or coverage exclusions to pass a gate.
- Report evidence, not claims. A statement that a command passed must include the command
  and its result.
- Stop and escalate when a change would affect another owner's file, a legal default, a
  canonical status, or an AC.

## 7. Spec change control

- A **spec patch** is a PR that changes any file under `SPEC/`, any `.feature` file, or a
  normative engineering document. It includes the affected acceptance scenario and the
  task mapping.
- A **policy change** is a new version with `effective_from`; existing versions remain
  immutable and traces keep their version.
- A **template change** is a new document template version; existing documents remain
  immutable.
- An **architectural change** needs an ADR under `docs/adr/` and a `DECISIONS.md` entry.
- `SPEC_VERSION` in `SPEC/00_INDEX.md` follows: patch for clarification, minor for additive
  normative content, major for a breaking normative change.
- The sequence is: patch the specification, update the AC/feature, update the task, then
  implement. If implementation reveals a spec defect, patch it in the same PR and say so
  explicitly.
- Spec lint must pass. `python3 tools/spec_lint.py` is a required check; a lint rule is not
  bypassed, it is fixed or changed with lead approval.

## 8. Security and privacy rules

- Secrets come from environment variables or the secret manager; `.env` is gitignored.
  `.env.example` and `.env.prod.example` contain names and safe defaults only.
- Run `gitleaks` before every push; CI runs it on every PR. A detected secret is rotated,
  not deleted from history by amending a PR.
- Authentication and authorization are enforced server-side on every route and tool.
  Hiding a UI element is not authorization.
- Cookies are `HttpOnly`, `SameSite=Lax`, and `Secure` when served over HTTPS. Sessions
  rotate on login; CSRF tokens are required for state-changing browser forms.
- SQL is parameterized. ORM models are never built from untrusted field names.
- Untrusted text (CV, NL intake, document fields) is data, never code. Document templates
  escape substituted values; Jinja autoescape stays on for HTML and DOCX templates.
- External HTTP targets are allowlisted. The demo makes no outbound call except the
  configured LLM provider when AI mode is enabled and `OFFLINE=0`.
- File uploads are type-checked, size-limited, stored outside the web root, and never
  executed. Generated download names are derived from stored metadata, not user input.
- Dependencies are audited in CI; high and critical vulnerabilities block merge unless a
  documented, time-bounded exception is approved by the lead.
- No telemetry, no analytics, no third-party fonts or CDNs, no `docker.sock`, no host mounts
  in the production compose.
- Audit entries are append-only and hash-chained; the verification endpoint is admin-only.

## 9. Scope control

- The out-of-scope list in `SPEC/01_PRD.yaml` and `docs/PROJECT.md` is binding: payroll
  calculation, sourcing/ATS, real SSO/CNAS/CNAM integration, performance reviews,
  multi-tenancy, and a mobile app are not implemented.
- Tier-1 items are implemented only after all Tier-0 acceptance criteria and gates pass.
- A request that changes scope is answered with a proposal and a task/AC gap report, not
  with an implementation in the current PR.
- The `time_off` absence type is policy-only and is never presented as a statutory right.

## 10. Review and escalation

- The reviewer agent is independent from the author. It does not edit code and does not
  approve its own work.
- Human review is final. The reviewer agent produces findings by severity and an explicit
  recommendation, never a merge.
- Escalate to the lead when: a canonical name/status/route would change, a legal value is
  missing, a dependency is unmaintained, a gate cannot pass without weakening, a file
  outside the task ownership must change, or two specifications conflict.
- Record accepted exceptions in the PR and, when durable, in `docs/DECISIONS.md`.

## 11. Architecture and code patterns

[`PATTERNS.md`](PATTERNS.md) is normative together with this file. The short version:

- One use case = one class = one public `execute` = one transaction.
- Domain rules live in aggregate methods or the policy engine, never in routers, templates,
  SQL, or scheduled jobs.
- Every external dependency crosses a port; adapters are constructed only in `bootstrap`.
- Repositories speak aggregates; query services return DTOs for reads. No `Repository[T]`,
  no query DSL in a repository, no ORM row in a template.
- Persistence uses explicit data mappers and optimistic locking; no lazy loading.
- Dependencies are constructor arguments; no service locator, global container, or
  import-time singleton.
- Prefer immutable value objects and typed errors; no boolean flag parameters that change
  behaviour, no `**kwargs` plumbing across layers.
- No speculative generic base classes or interfaces with a single implementation and no
  test fake. Add the abstraction when the second case arrives.
- Naming and layout follow the tables in `PATTERNS.md` §8; no `utils.py`, `helpers.py`,
  `base_service.py`, `Manager`, `Processor`, or `Impl` dumping grounds.
- The anti-patterns in `PATTERNS.md` §9 are review blockers.

## 12. Test quality

Quantitative gates live in §3 and `TESTING.md`; the qualitative contract lives in
[`TEST_QUALITY.md`](TEST_QUALITY.md). The short version:

- every changed behaviour has happy, negative, and boundary tests where a boundary exists;
- side effects are asserted: audit row, event/outbox row, idempotency record, notification;
- state machines test every allowed transition and every forbidden transition;
- authorization tests cover allow and deny for each role/scope, self-approval, delegation,
  and disabled users;
- idempotency tests cover replay, payload mismatch, and concurrent duplicate;
- migrations test upgrade, backfill, downgrade, and a single head;
- i18n tests cover all locales, fallback, plurals 1/2/5/19/20/101, and glossary terms;
- no `time.sleep`, no network, no wall clock, no `pytest.skip` for a green path, no
  `assert True`, no assertion-free test;
- the PR includes the filled matrix, not just coverage percentages.

Cheap static checks run in CI: `tools/check_test_quality.py` and `tools/check_clock.py`.
They do not replace the matrix or review.

## 13. Checkpoints

[`CHECKPOINTS.md`](CHECKPOINTS.md) is normative. After every significant step and before
merge:

- run `make checkpoint BASE=origin/main SCOPE=task|feature|release` and use the level it
  computes; do not lower it by hand;
- run the gates and the dimension-specific evidence (security, data, performance, i18n);
- record findings by severity and the decision: fix now, owned task with date, or lead
  acceptance;
- a blocker blocks merge; a major without an owner is unresolved; a minor is recorded, not
  silently dropped;
- a feature checkpoint is end-to-end; a task checkpoint covers the task and the feature parts
  it could break; a release checkpoint covers delivery, rollback, and the prod harness.
