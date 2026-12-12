# Testing and quality gates (StaffLoop)

Status: normative. The strategy is the test pyramid plus property-based checks at the
domain edge. The acceptance criteria are in `SPEC/10_ACCEPTANCE.md`; the scenarios are in
`specs/features/AC-*.feature`; this document defines how they are executed and gated.

## 1. Test pyramid

| Layer | Scope | Proportion | Tooling | Database |
|---|---|---|---|---|
| Unit | domain invariants, calculators, policy AST, ranking | about 65% of tests | pytest, Hypothesis | no |
| Integration | repositories, mappers, UoW, outbox, DLQ, idempotency, circuit breaker | about 20% | pytest, Postgres 16 | yes |
| Acceptance | AC-01 through AC-16 at application/API level | about 10% | pytest-bdd | yes |
| Contract | OpenAPI snapshot, agent-tool JSON schemas, DOCX fields, i18n catalogs | about 3% | pytest, jsonschema | no |
| E2E | browser flows, role switcher, demo anchor, offline banner | about 2% | pytest-playwright, Chromium | yes |
| Non-functional | security scans, prod smoke, mutation (Tier-1) | continuous | gitleaks, bandit, semgrep, trivy, mutmut | varies |

The proportions guide effort, not a gate. A change with no unit test but a valid acceptance
test is acceptable when the logic is trivial; a change to a calculator or a policy branch
without a unit test is not.

## 2. Coverage gates

All coverage is **branch coverage**, measured by `coverage.py`.

| Gate | Threshold | Scope |
|---|---|---|
| Domain | **90%** | `src/staffloop/domain` |
| Overall | **80%** | `src/staffloop`, exclusions below |
| Changed lines | **85%** | lines changed against `origin/main` |
| AC coverage | **all AC-01 through AC-16** | every feature collected, every scenario passing |

The ratchet is monotonic: thresholds never decrease. If a change makes a gate impossible,
add tests or split the code; do not lower the threshold, skip a test, or add a blanket
exclusion. A threshold change requires an ADR and lead approval; no such change exists in
Phase 0.

### 2.1 Coverage scope and exclusions

Source: `src/staffloop`. Excluded with a stated reason:

- `src/staffloop/bootstrap/*` — process wiring, exercised by the app factory smoke test.
- `src/staffloop/migrations/*` and `migrations/*` — declarative Alembic revisions, exercised
  by the migration upgrade test.
- `src/staffloop/interfaces/web/templates/*` — Jinja templates, exercised by e2e.
- `**/__main__.py` — process entry points.
- `if TYPE_CHECKING:` blocks and `@abstractmethod` bodies — no executable behaviour.

No other exclusions. A new `# pragma: no cover` needs a comment naming the reason and a
reviewer check. Blanket patterns such as `src/staffloop/*` are forbidden.

### 2.2 Configuration

`pyproject.toml` (T01) contains the equivalent of:

```toml
[tool.coverage.run]
branch = true
source = ["src/staffloop"]
parallel = true
omit = [
  "src/staffloop/bootstrap/*",
  "src/staffloop/migrations/*",
  "migrations/*",
  "src/staffloop/interfaces/web/templates/*",
  "*/__main__.py",
]

[tool.coverage.report]
fail_under = 80
show_missing = true
skip_covered = true
precision = 2

[tool.pytest.ini_options]
addopts = "-ra --strict-markers --strict-config"
markers = [
  "unit",
  "integration",
  "acceptance",
  "contract",
  "e2e",
  "prod_smoke",
  "fault_injection",
  "security",
  "offline",
  "slow",
]
```

Each test job writes a parallel coverage data file; the `coverage` job combines them:

```bash
uv run coverage combine
uv run coverage report --fail-under=80
uv run coverage report --include="src/staffloop/domain/*" --fail-under=90
uv run coverage xml -o coverage.xml
uv run diff-cover coverage.xml --compare-branch=origin/main --fail-under=85
```

CI fetches full history (`fetch-depth: 0`) so `origin/main` is available for `diff-cover`.

### 2.3 Qualitative test quality

Branch coverage is a floor. The normative contract is
[`TEST_QUALITY.md`](TEST_QUALITY.md): the required matrix (happy, negative, boundary, side
effects), test design rules, traceability, mutation testing, flaky policy, and PR evidence.
`make test-quality` runs the static guards (`tools/check_test_quality.py`,
`tools/check_clock.py`); the matrix and the review cover what static analysis cannot.

## 3. Commands

Local commands, from a bootstrapped checkout:

```bash
make bootstrap                 # uv sync --frozen --all-extras; pre-commit install
make lint                      # ruff format --check .; ruff check .; lint-imports
make type                      # mypy --strict domain application; mypy src/staffloop
make test-unit                 # pytest -m unit
make test-integration          # pytest -m integration
make test-acceptance           # pytest -m acceptance
make test-contract             # pytest -m contract
make test-e2e                  # compose up; pytest -m e2e
make coverage                  # combine and enforce 90/80/85
make spec                      # python3 tools/spec_lint.py
make i18n                      # uv run python -m staffloop.i18n.lint
make security                  # bandit, pip-audit, SBOM (gitleaks runs in CI)
make test-quality              # static test-quality and wall-clock guards
make checkpoint                # scaled self-review checklist (CHECKPOINTS.md)
make verify                    # lint + type + test-quality + coverage + spec + i18n
make verify-full               # verify + contract + e2e + prod smoke
```

Raw equivalents:

```bash
uv sync --frozen --all-extras
uv run ruff format --check .
uv run ruff check .
uv run lint-imports
uv run mypy --strict src/staffloop/domain src/staffloop/application
uv run mypy src/staffloop
uv run pytest -m unit
uv run pytest -m integration
uv run pytest -m acceptance
uv run pytest -m contract
uv run pytest -m e2e
python3 tools/spec_lint.py
uv run python -m staffloop.i18n.lint
```

Environment for integration and acceptance:

```bash
export DATABASE_URL='postgresql+psycopg://staffloop:staffloop@127.0.0.1:5432/staffloop_test'
export TEST_DATABASE_URL="$DATABASE_URL"
export OFFLINE=1
export LOG_LLM=0
export TZ=UTC
```

Integration and acceptance tests require PostgreSQL 16. CI provides it as a service;
locally `docker compose -f compose.yaml up -d db` starts it. Tests create one PostgreSQL
schema per xdist worker and run migrations once per worker.

## 4. Test data and doubles

- **Factories.** `factory_boy` 3.x with a fixed `Faker` seed (`1337`) in
  `tests/factories/`. Domain builders are explicit functions for legal dates and amounts;
  randomness is never used for a date that a legal assertion depends on.
- **Seed.** `python -m staffloop.cli seed` loads `SPEC/06_SEED.yaml`: DocumentExpert Demo,
  four org units, three schedules, twelve-plus personas, HR on maternity (126 days),
  delegation to the director, coverage requirements, blackout, balances, and the
  `hr_user_active: false` anchor.
- **Clock.** Tests use the virtual clock backed by `demo_state`. A test sets an instant
  explicitly; no test reads wall-clock time. `Clock.now()` is the only source.
- **Fakes.** `FakeLLMAdapter` returns golden structured outputs from `tests/golden/llm/`;
  `FakeDocumentRenderer` returns a deterministic DOCX byte marker and hash; `FakeClock` is
  the virtual clock.
- **No live LLM.** CI never calls a provider. `OFFLINE=1` is the default in tests. `respx`
  asserts that no outbound HTTP request is made; a test that needs to simulate a provider
  uses the fault-injecting adapter.
- **Isolation.** One transaction per test, rolled back; integration tests use savepoints
  where a test needs to observe commits (outbox, idempotency). No test depends on another
  test's writes or ordering.
- **Deterministic ids.** UUIDs are injected through a test id factory or asserted by
  structure, not by a random value. Timestamps come from the virtual clock.

## 5. Property-based testing with Hypothesis

Profiles:

| Profile | `max_examples` | Deadline | Database | Use |
|---|---|---|---|---|
| `default` | 50 | 2000 ms | local | local development |
| `ci` | 100 | 2000 ms | none | CI |
| `nightly` | 1000 | 5000 ms | none | nightly workflow |

Properties to cover:

- `DateRange` intersection, length, containment, and reversed-range rejection.
- Annual leave charge: calendar days minus non-working holidays, independent of range order.
- Balance arithmetic: `available = accrued - reserved - used`; never negative; reserve and
  release are symmetric.
- Sick split: employer-paid days per episode at most 5, per calendar year at most 15, the
  remainder is CNAS, and the sum equals the episode length.
- Policy AST evaluation: `all`/`any`/`not` and comparisons agree with a reference evaluator;
  no rule can raise an unhandled exception on valid facts.
- Alternatives ranking: deterministic total order; no duplicate ranges; every alternative
  satisfies the requested unit and duration.
- Coverage calculation: a day is covered when the number of available employees meets the
  requirement; FTE and schedule patterns are respected.
- Effective dating: exactly one policy version is selected for every instant; the selection
  is stable under repeated evaluation.

Golden vectors from `SPEC/14_AVAILABILITY.md` and `SPEC/15_POLICY_ENGINE.md` are ordinary
example tests, not Hypothesis properties. They pin the legal values.

## 6. Fault injection and resilience tests

Required scenarios:

- HTTP timeout, connection error, and 500 produce retries only for transient errors; a 400
  is not retried.
- Retry exhaustion produces the documented failure and a DLQ entry where applicable.
- Five consecutive LLM failures open the circuit for 30 seconds; one half-open probe is
  allowed; success closes it; failure re-opens it.
- With the circuit open, the offline fallback returns a typed degraded result and the flow
  continues.
- Duplicate outbox delivery applies the side effect once.
- A duplicate event ID is ignored by the consumer.
- Two scheduler instances run the same job; the advisory lock allows one, and the job is
  idempotent for the run date.
- Two concurrent mutations on the same aggregate produce one success and one
  `ConcurrencyConflict`; no lost update.
- The same idempotency key with the same payload returns the stored response; with a
  different payload it returns 409; after the 24-hour TTL it is treated as a new request.
- A duplicate agent-tool confirmation with the same key does not create a second request.
- Database statement timeout is enforced at 5 seconds; request timeout at 60 seconds.
- LLM concurrency is limited to 4; the outbox batch is limited to 50.

These tests use `respx`, a fault-injecting adapter, two database sessions, and the virtual
clock. They are marked `fault_injection` and run in the integration/acceptance jobs and in
nightly.

## 7. Acceptance tests

- One feature per AC, bound with pytest-bdd; see [`SPEC_FLOW.md`](SPEC_FLOW.md).
- Every scenario is independent; the seed is applied per worker, mutations are rolled back.
- Acceptance tests assert observable outcomes at the application/API boundary: status,
  balance, absence, approval, trace, event, audit, document metadata, problem code.
- The acceptance job runs all scenarios with no skips. A skip or `xfail` needs a linked
  issue and lead approval; the default is failure.
- AC coverage is checked twice: `tools/spec_lint.py` verifies that every AC has a feature
  and scenario; the acceptance job verifies that every scenario passes.
- Browser-only behaviour (offline banner, role switcher, trace viewer) is covered by e2e,
  not by Gherkin selectors.

## 8. Contract tests

- **OpenAPI.** The generated OpenAPI document is compared with the committed snapshot
  `tests/contract/openapi.v1.json`. A change requires an explicit snapshot update in the
  same PR and a matching `SPEC/04_API.yaml` change. Breaking changes go to `/api/v1` only
  when additive; otherwise a new major version.
- **Agent tools.** Every tool input/output schema in `tests/contract/agent_tools/` is
  validated against `SPEC/12_AGENT_TOOLS.yaml`; every mutating tool declares
  `two_phase: true`; every tool declares a scope and idempotency support.
- **Documents.** Every DOCX template field map names existing domain fields; a missing field
  fails the contract test. Template families and locales are exactly four times three.
- **RFC 7807.** Error responses are `application/problem+json` with `code`, `detail`, and
  `request_id`; contract tests assert the shape for representative errors.

Contract tests run in the integration CI job (`-m "integration or contract"`).

## 9. i18n tests

- Catalogs parse as JSON for `ru`, `ro`, and `en`; `en` is the fallback.
- Every key used in templates and Python exists in all three catalogs; unused keys are
  reported; placeholder sets match across locales.
- Plural messages use Babel categories; fixtures cover 1, 2, 5, 19, 20, and 101 for each
  locale.
- Glossary terms in `config/i18n/glossary.yaml` are exact in `ro`; a synonym or a
  mixed-language string fails the lint.
- DOCX templates use the same glossary and locale formats; date and number formats are
  locale-specific, not hardcoded.
- `uv run python -m staffloop.i18n.lint` exits non-zero on any violation.

## 10. Security tests

- `gitleaks` over the working tree and the commit range; a finding blocks merge.
- `bandit` over `src/`; `semgrep` with Python and OWASP rules; `trivy fs` for vulnerable
  dependencies and misconfigurations; `pip-audit` for the exported lockfile.
- Authorization matrix tests: every role and every route/tool; self-approval denied;
  subtree scoping; accountant cannot see medical details; candidate token limited to offer
  acceptance.
- Session and CSRF: cookie flags, rotation on login, CSRF rejection on a state-changing form
  without a token.
- Input handling: SQL injection attempts are parameterized and harmless; uploaded files are
  type/size checked; document fields are escaped.
- No secrets in fixtures, logs, or error payloads; problem details do not include stack
  traces or PII.
- Offline guard: no outbound socket connection in tests; a deliberate attempt is blocked and
  logged.

## 11. E2E tests

- `pytest-playwright` with Chromium; the app and Postgres start from `compose.yaml` with
  `OFFLINE=1` and the seeded demo.
- Cover: login as each demo role, employee cabinet, manager inbox, director exceptions, HR
  pipeline, accountant exports, company calendar, admin policy view, trace viewer, demo
  panel (clock/reset/toggle user/ledger), offline banner, and the HR-disabled anchor.
- No sleeps; wait for explicit UI states. Use stable `data-testid` attributes in tests, not
  CSS chains.
- Artifacts on failure: trace, screenshot, video, compose logs, browser console. Retain for
  seven days.
- E2E retries once. Unit, integration, and acceptance tests never retry.

## 12. Flaky policy

- No retries for unit, integration, or acceptance tests. A flaky test is a defect.
- E2E retries at most once; the retry is visible in the report and does not hide a failure
  pattern.
- Quarantine requires: a linked issue, the `flaky` label, the exact failing command, and the
  owner. Quarantine is time-boxed to three days.
- No `time.sleep`, wall-clock assertions, ordering assumptions, shared mutable fixtures, or
  network access in tests.
- A test that fails intermittently is fixed or quarantined before the next merge; it is not
  marked `skip` without the same issue.
- Nightly failures are triaged the next working day; mutation and e2e failures are not
  ignored because they are non-blocking.

## 13. Mutation testing (Tier-1)

- Tool: `mutmut` on `src/staffloop/domain`.
- Schedule: nightly workflow only; not a merge gate.
- Command: `uv run mutmut run --paths-to-mutate src/staffloop/domain` with the unit test
  runner. Report the mutation score and surviving mutants.
- Target: at least 70% mutation score in `domain`; survivors are triaged and either killed
  by a test or documented as equivalent.
- Mutation results never justify lowering coverage thresholds.

## 14. Phase 1 baseline validation

T01 introduced the application skeleton; the specification package remains normative.
Validate both:

```bash
make verify
python3 tools/spec_lint.py
python3 -c "import yaml, pathlib; [yaml.safe_load(p.read_text()) for p in pathlib.Path('.').rglob('*.y*ml') if '.venv' not in str(p)]"
grep -R "^Feature: AC-" specs/features | wc -l
grep -R "^[[:space:]]*Scenario" specs/features | wc -l
```

Expected: `make verify` green (lint, type, coverage 86%+ overall / 100% domain at T01,
spec lint, i18n lint); 16 feature files; at least one scenario per feature; every YAML file
parses. Business-flow tests and Gherkin step definitions arrive with T02 and the following
tasks. The lead reviews `git status` and the file list.
