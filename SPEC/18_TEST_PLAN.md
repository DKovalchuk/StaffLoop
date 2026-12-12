# 18 — Test Plan

**Status:** Phase 0 specification. No application test has been executed; this plan is
normative for Phase 1.
**SPEC_VERSION:** 1.1.0
**Owner:** W6 (QA/delivery). Implementation owners: T01 (harness/CI), T14 (e2e/security).
**Companion documents:** `docs/engineering/TESTING.md` (normative test strategy),
`10_ACCEPTANCE.md` (AC source), `specs/features/AC-*.feature` (executable scenarios),
`08_NFR.yaml` (reliability/security budgets), `11_DATA_MODEL.sql`, `12_AGENT_TOOLS.yaml`,
`13_RBAC_MATRIX.md`, `14_AVAILABILITY.md`, `15_POLICY_ENGINE.md`, `16_DOCUMENTS.md`.

If this plan and `docs/engineering/TESTING.md` disagree, the engineering document wins for
tooling and commands; this file wins for AC/legal coverage detail. Any change needs a spec
patch and an ADR only if a threshold changes.

---

## 1. Scope and quality objectives

The plan verifies that StaffLoop is demo-complete and honest:

- all Tier-0 flows work with the LLM disabled and no keys;
- the deterministic core owns dates, balances, notice, compensation, coverage, and policy;
- humans decide hire, fire, discipline, exceptions, and signatures;
- every decision has a replayable trace and every mutation has an idempotency path;
- documents, exports, audit, and access control are first-class;
- the package is reproducible, private, and free of secrets, telemetry, and real PII.

Out of scope: performance/load certification, real SSO/CNAS/CNAM integrations, payroll
calculation, multi-tenancy, mobile, public deployment, and production SLAs. The local demo
budgets in `08_NFR.yaml` are not production guarantees.

---

## 2. Quality gates (must match `00_INDEX.md` and `docs/engineering/TESTING.md`)

All coverage is **branch coverage**, measured by `coverage.py`.

| Gate | Threshold | Scope | Enforcement |
|---|---|---|---|
| Domain | **≥90%** | `src/staffloop/domain` | `coverage report --include="src/staffloop/domain/*" --fail-under=90` |
| Overall | **≥80%** | `src/staffloop` with stated exclusions | `coverage report --fail-under=80` |
| Changed lines | **≥85%** | lines changed against `origin/main` | `diff-cover coverage.xml --compare-branch=origin/main --fail-under=85` |
| Acceptance | **all AC-01–AC-16 covered and passing** | every feature collected, every scenario passing | `spec_lint` + acceptance job with no skips/xfails |

Rules:

- Thresholds are **monotonic**: they never decrease. A threshold change requires an ADR and
  lead approval; no such change exists in Phase 0.
- CI blocks merge on any gate. The CI file is never edited to lower a threshold.
- A skip or `xfail` in acceptance needs a linked issue and lead approval; the default is
  failure.
- "All AC covered" is checked twice: `tools/spec_lint.py` verifies AC → feature → task, and
  the acceptance job verifies every scenario passes.

### 2.1 Coverage scope and exclusions

Source: `src/staffloop`. Excluded, each with a reason:

| Exclusion | Reason | Exercised by |
|---|---|---|
| `src/staffloop/bootstrap/*` | process wiring | app-factory smoke test |
| `src/staffloop/migrations/*`, `migrations/*` | declarative Alembic revisions | migration upgrade test |
| `src/staffloop/interfaces/web/templates/*` | Jinja templates | e2e |
| `**/__main__.py` | process entry points | smoke |
| `if TYPE_CHECKING:` and `@abstractmethod` bodies | no executable behaviour | static analysis |

No other exclusions. `# pragma: no cover` needs a comment naming the reason and reviewer
check. Blanket patterns (for example `src/staffloop/*`) are forbidden.

### 2.2 Exact coverage commands (from `docs/engineering/TESTING.md`)

```bash
uv run coverage combine
uv run coverage report --fail-under=80
uv run coverage report --include="src/staffloop/domain/*" --fail-under=90
uv run coverage xml -o coverage.xml
uv run diff-cover coverage.xml --compare-branch=origin/main --fail-under=85
```

CI uses `fetch-depth: 0` so `origin/main` exists. The job fails if `coverage combine` finds no
data, a source file is unexpectedly omitted, or any threshold is below target.

---

## 3. Test pyramid and planned volume

| Layer | Scope | Share | Planned tests | Database | Tooling |
|---|---|---|---|---|---|
| Unit | domain invariants, calculators, AST, ranking, date arithmetic | ~65% | ~420 | no | pytest, Hypothesis |
| Integration | repositories, mappers, UoW, outbox/DLQ, idempotency, circuit breaker, scheduler, audit | ~20% | ~130 | Postgres 16 | pytest, respx, two sessions |
| Acceptance | AC-01–AC-16 at application/API level | ~10% | ~66 scenarios / 16 features | Postgres 16 | pytest-bdd |
| Contract | OpenAPI snapshot, agent-tool JSON schemas, DOCX field maps, i18n catalogs, RFC 7807 | ~3% | ~20 | no | pytest, jsonschema |
| E2E | browser flows, role switcher, anchor, offline, exports, trace | ~2% | 15 scenarios | Postgres 16 | pytest-playwright, Chromium |
| Non-functional | security scans, prod smoke, mutation (Tier-1) | continuous | n/a | varies | gitleaks, bandit, semgrep, trivy, pip-audit, mutmut |

The counts are planning estimates, not measurements. Proportions guide effort; a trivial
change may be covered by acceptance only, but a calculator or policy branch requires a unit
test (`docs/engineering/TESTING.md` §1).

---

## 4. Environment and tooling

| Concern | Value |
|---|---|
| Runtime | Python 3.12, `uv` with a locked environment |
| Database | PostgreSQL 16; `postgresql+psycopg://<user>:<password>@<host>:<port>/<database>`; one schema per xdist worker |
| Test runner | pytest 8, `pytest-xdist`, `pytest-rerunfailures` (e2e only), `--strict-markers --strict-config` |
| Acceptance | pytest-bdd, one feature per AC |
| Property tests | Hypothesis, profiles `default`/`ci`/`nightly` |
| Browser | pytest-playwright + pinned Chromium; 1920×1080 for e2e-record, default viewport otherwise |
| HTTP fault injection | `respx`, fault-injecting LLM adapter, fake clock |
| Coverage | coverage.py (branch, parallel), diff-cover |
| Static | ruff format/check, ruff S, mypy (strict domain/application), lint-imports |
| Security | gitleaks, bandit, semgrep (Python + OWASP), trivy fs/image, pip-audit, CycloneDX SBOM |
| Mutation | mutmut, nightly only, Tier-1 |
| Markers | `unit`, `integration`, `acceptance`, `contract`, `e2e`, `prod_smoke`, `fault_injection`, `security`, `slow`; add `offline` for AC-07 (used by `08_NFR`, register in T01) |
| Timezone | `TZ=UTC` in tests; app business dates use `Clock.now()` and `Europe/Chisinau` |
| Offline | `OFFLINE=1` default; `LOG_LLM=0`; no live provider calls |
| OS | Linux CI runner; local developer machine; no Windows-specific path assumptions |

Required environment for integration/acceptance:

```bash
export DATABASE_URL='postgresql+psycopg://staffloop:staffloop@127.0.0.1:5432/staffloop_test'
export TEST_DATABASE_URL="$DATABASE_URL"
export OFFLINE=1
export LOG_LLM=0
export TZ=UTC
```

---

## 5. Test data, factories, and doubles

- **Factories:** `factory_boy` 3.x with fixed Faker seed `1337`; explicit builders for legal
  dates and amounts. Randomness never decides a date or amount that a legal assertion uses.
- **Seed:** `python -m staffloop.cli seed` from `SPEC/06_SEED.yaml`: DocumentExpert Demo, four
  org units, three schedules, 12+ personas, HR on maternity 126 days, delegation to the
  director, coverage requirements, blackout, balances, one auto-approve request, one coverage
  conflict, one hiring requisition/candidate, and `hr_user_active: false`.
- **Clock:** virtual `Clock.now()` backed by `demo_state`; test sets an instant explicitly; no
  wall-clock reads; no `datetime.now()`/`date.today()` in domain/application.
- **LLM:** `FakeLLMAdapter` returns golden structured outputs from `tests/golden/llm/`; CI never
  calls a provider; `respx` asserts no outbound request.
- **Documents:** `FakeDocumentRenderer` returns deterministic bytes + hash for unit tests; at
  least one contract/integration test renders real DOCX with `docxtpl` and parses it.
- **Isolation:** one transaction per test, rolled back; savepoints where commits must be
  observed (outbox, idempotency); per-worker schema `test_<worker_id>`; no order dependence.
- **IDs/timestamps:** deterministic UUID factory or structural assertions; timestamps from the
  virtual clock.
- **Synthetic data only:** no real CVs, IDNP, e-mails, phone numbers, medical records, or
  customer data. "Looks real" fixtures are generated and labelled synthetic.

---

## 6. Unit tests (domain, property-based)

Required areas:

| Area | Tests |
|---|---|
| Value objects | `DateRange` intersection/containment/length/reversed rejection; `Days`/`Hours`; `Money` rounding; `EmployeeId` |
| Leave arithmetic | calendar days minus non-working holidays; holiday-only range; leap day; DST-safe date-only math; 28 vs 2028 working days |
| Balances | `available = accrued − reserved − used`; reserve/release symmetry; no negative; year rollover; all unused compensated |
| Sick split | 5/episode, 15/year, remainder CNAS, sum = episode length, year reset; Tier-0 one sick request = one episode, adjacent requests not merged, attributed to the `starts_on` calendar year (`verify: true`, OQ-LEGAL-05) |
| Notice/last day | 14 calendar days; 1 month roles; 7-day withdrawal; art. 85(2) null → `NOTICE_RULE_MISSING`; proposed last-working-day default (`submitted + 1`, walk back to a working day) |
| Probation | max 6 months; 30 calendar days unqualified; sick excluded; one per contract; fail before expiry |
| Maternity | 126 (70+56), 140, 182; parental paid/unpaid boundaries; 15-working-day return notice |
| Unpaid | ≤120 with consent; 14/year parent exception; policy-only `time_off` |
| Policy AST | `all/any/not` + comparisons match a reference evaluator; no `eval`; no unhandled exception on valid facts; short-circuit and typing |
| Alternatives | deterministic total order; exactly 3; no duplicates; each satisfies balance/coverage/blackout/duration; ranking by slack/impact/distance/preference |
| Availability | weekly, rotation 2/2, hourly/0.5 FTE; holiday exclusion; coverage threshold; blackout; timezone |
| Effective dating | exactly one policy version per instant; stable repeated selection; historical replay |
| Sealing | scorecards sealed until both submitted; no path leaks the other scorecard |

Hypothesis profiles: `default` 50 examples/2 s; `ci` 100/2 s; `nightly` 1000/5 s. Golden
vectors from `14_AVAILABILITY.md` and `15_POLICY_ENGINE.md` are example tests, not properties.

---

## 7. Integration tests (Postgres, adapters)

| Area | Tests |
|---|---|
| Repositories/mappers | round-trip for each aggregate; version column increments; no lazy N+1 for demo pages |
| Unit of Work | one transaction for request + approval + absence + outbox; rollback leaves no partial state |
| Outbox/DLQ | exactly-once side effect on redelivery; duplicate event ignored; DLQ after 5 attempts; manual replay is idempotent |
| Idempotency | same key/payload replays stored response; different payload 409; TTL 24 h; concurrent duplicates produce one effect |
| Circuit breaker | 5 failures → open 30 s; one half-open probe; success closes; open state returns degraded fallback |
| Scheduler | two instances + advisory lock → one run; job idempotent for the run date; clock tick runs due jobs once |
| Optimistic locking | concurrent version conflict → 409; no lost update; UI shows conflict |
| Audit | hash chain verifies; tamper breaks at seq N; append-only; actor/delegation fields |
| Policy traces | frozen facts snapshot; policy version recorded; replay reproduces outcome; historical version immutable |
| RBAC/SoD | every route/tool × every role; self-approval denied; director→owner; HR→director; subtree ABAC; accountant medical masking |
| Agent tokens | scoped, hashed at rest, expiry, revocation, no escalation; `agent on_behalf_of` audit |
| Documents | 4 families × 3 locales; SHA-256; immutable storage; dossier manifest; CSV columns/pay codes; no PDF |
| Migrations | upgrade on empty DB and previous schema; second upgrade no-op; one Alembic head; data migrations idempotent |

Integration tests run against a real PostgreSQL 16, not SQLite. `respx` blocks outbound HTTP
unless a fault scenario explicitly registers a route.

---

## 8. Acceptance tests (pytest-bdd)

- One `specs/features/AC-XX-*.feature` per AC; scenarios are independent, English, domain
  language, no UI selectors.
- pytest-bdd binds steps to application/API level; assertions include status, balance,
  absence, approval, trace, event, audit, document metadata, and problem code.
- Seed per worker; mutations rolled back; every scenario passing with no skip/xfail.
- Browser-only behaviour (banner, role switcher, trace rendering) belongs to e2e, not
  Gherkin.
- Every PR starts with a failing acceptance test for the affected AC; a spec change updates
  `10_ACCEPTANCE.md`, the feature, and the task mapping in the same PR.

AC-01–AC-16 mapping is in §11; legal edge cases are in §12.

---

## 9. Contract tests

| Contract | Test |
|---|---|
| OpenAPI | generated document equals `tests/contract/openapi.v1.json`; a change requires a snapshot update and `04_API.yaml` change |
| Problem details | `application/problem+json` with `code`, `detail`, `request_id`; representative 4xx/5xx |
| Agent tools | every input/output schema validates against `12_AGENT_TOOLS.yaml`; every mutating tool `two_phase: true`; scope + idempotency declared |
| Documents | every DOCX field map names an existing domain field; exactly 4 families × 3 locales; template version + SHA-256 |
| i18n | catalogs parse; placeholder sets match; plural categories complete; glossary exact |
| CSV | stable columns for `pontaj`/`borderou`; pay codes match `16_DOCUMENTS.md`; no formula-injection prefix |

---

## 10. E2E tests (pytest-playwright)

Setup: `docker compose -f compose.yaml up -d --build`; wait for `/readyz`; `OFFLINE=1`;
seeded demo; Chromium. Rules: no sleeps, wait for explicit UI states, use stable
`data-testid`/roles, no CSS chains, artifacts on failure (trace, screenshot, video, compose
logs, console), retained 7 days. E2E retries once; unit/integration/acceptance never retry.

Required coverage: login as each demo role, cabinet, manager inbox, director exceptions, HR
pipeline, accountant exports, company calendar, policy view, trace viewer, demo panel
(clock/reset/toggle/ledger), offline banner, HR-disabled anchor, and at least the demo-critical
forms. Scenario catalogue is in §19.

Accessibility: axe scan on P02, P03, P05, P08, P10, P15 (WCAG 2.1 AA target); keyboard path
for the demo flows; form-control budget ≤8 per step. A11y failures are defects; whether the
scan is a required CI check is decided in T14 (target: required for demo-critical pages).

---

## 11. AC-01–AC-16 coverage matrix

Primary levels follow `10_ACCEPTANCE.md`; supporting levels are additional checks in this plan.

| AC | Capability | Feature | Primary levels (10_ACCEPTANCE) | Supporting checks | Key assertions / legal edges |
|---|---|---|---|---|---|
| AC-01 | Hire end-to-end | `AC-01-hire.feature` | acceptance + e2e | unit, integration, contract | no auto-reject; citations; 3 slots; blind scorecards; dissent; offer one-time + idempotent; Employee + CIM + schedule + probation + accrual + checklist atomic |
| AC-02 | Leave auto-approve | `AC-02-leave-auto-approve.feature` | acceptance + e2e | unit, integration | ≤3 days; sufficient balance; covered; no blackout; holidays excluded; trace; veto reverses absence/restores balance |
| AC-03 | Leave conflict alternatives | `AC-03-leave-conflict.feature` | acceptance + e2e | unit, integration | exactly 3 ranked alternatives; deterministic; coverage/balance/blackout/duration; manager/delegate decision; sick during annual leave edge |
| AC-04 | Sick record | `AC-04-sick.feature` | acceptance | integration, unit (supporting) | no approval; 5/15 split; certificate reference; coverage alert; borderou row; no diagnosis; medical data restricted; overlapping work period uses salary, not indemnity (documented assumption) |
| AC-05 | Offboarding | `AC-05-offboarding.feature` | acceptance + e2e | unit, integration | notice 14 days/1 month roles; last day uses the Tier-0 proposed counting default (`15_POLICY_ENGINE` §15.2, `verify: true`, OQ-LEGAL-04); art. 85(2) is null → `NOTICE_RULE_MISSING` (OQ-LEGAL-03); all unused days compensated; checklist owners; revocation at X; pending cancel/reassign; alumni; no auto-termination |
| AC-06 | HR disabled anchor | `AC-06-hr-disabled.feature` | acceptance + e2e | integration | HR maternity 126; account disabled; delegation to director; all flows complete; delegated actor/rule in audit; no orphan approvals; HR's own request routed before disable |
| AC-07 | Offline demo | `AC-07-offline.feature` | integration + e2e | unit, contract | `OFFLINE=1`, no keys; outbound blocked; form/manual fallback; deterministic summaries; no provider error; all flows pass |
| AC-08 | i18n | `AC-08-i18n.feature` | integration + e2e | unit, contract | ru/ro/en; fallback en; plurals 1/2/5/19/20/101; glossary exact; DOCX labels; dates/numbers; week Monday; timezone |
| AC-09 | RBAC / SoD / delegation | `AC-09-rbac.feature` | integration | contract | every route/tool; self-approval denied; director→owner; HR→director; subtree ABAC; accountant medical masking; agent token scope; absent approver fallback |
| AC-10 | Audit replay | `AC-10-audit-replay.feature` | integration | unit, e2e (trace) | stale facts/version replay; frozen snapshot; immutable policy version; hash chain; tamper detection |
| AC-11 | Documents | `AC-11-documents.feature` | integration + contract | e2e | DOCX 4×3; SHA-256; immutable; dossier ZIP manifest; CSV columns/pay codes; no PDF; legal text from templates |
| AC-12 | Agent tools | `AC-12-agent-tools.feature` | integration + contract | security | `dry_run` no mutation; single-use confirm; idempotency; audit `agent on_behalf_of`; token expiry/revoke; server revalidates facts |
| AC-13 | Holidays / calendar | `AC-13-holidays.feature` | unit + acceptance | integration, e2e | 2026 fixed list; computed Orthodox Easter; Easter days 1–2; Monday after Easter; Monday one week after; hram/transfers configurable; open hram/transfer values fail closed (`OQ-LEGAL-07/08`); no double count |
| AC-14 | Sick split cap | `AC-14-sick-cap.feature` | unit + acceptance | integration | 5/episode; 15/year; CNAS remainder; yearly reset; episode boundary; no approval; coverage/payroll |
| AC-15 | Effective-dated policy | `AC-15-policy-version.feature` | unit + acceptance | integration, e2e | 2028 fixture 22 working days; `effective_from/to`; trace records version; no code change; not applied in 2026; historical replay |
| AC-16 | Leave validity | `AC-16-leave-validity.feature` | unit + acceptance | integration | first-year after 6 months; split part ≥14; unpaid ≤120; maternity 126/140/182; FTE/probation/documents; clear reasons |

Traceability checks: every feature has at least one scenario; every AC has a task (T01–T15);
every test carries an `ac` marker; `tools/spec_lint.py` fails on a missing link.

---

## 12. Legal edge-case matrix

Values are configuration defaults with sources, not legal advice. Tests assert the config and
the behavior; a legal value change is a policy/config version change, not a code edit.

| Topic | Locked rule / value | Source | Test focus |
|---|---|---|---|
| Annual leave | min 28 calendar days; non-working holidays excluded | art. 113(1), 115(1) | charge arithmetic; holiday-only range; 28-day boundary |
| First year | leave after 6 months; exceptions per policy | art. 115(5) | day before/at 6 months; allowed categories; rejection reason |
| Split | one part ≥14 calendar days | art. 115(6) | 13/14 boundary; multiple segments; total preserved |
| Order | leave granted by employer order | art. 115 | order generated, numbered, human-signed; no auto-signature |
| Holidays | art. 111(1) fixed list; Easter days 1–2; Monday after Easter; Monday one week after; local hram; transfers art. 111(5) | art. 111 | 2026 config; computed Orthodox Easter from `config/calendars/md-2026.yaml`, cross-checked against `14_AVAILABILITY.md` §5.1 (2026-04-12/13, 2026-04-20) and an independent calculation; no double count; hram and 2026 transfers are open/empty (`OQ-LEGAL-07/08`) → `verify: true`, fail closed, do not invent a date |
| Leave reform | 22 working days, staged from 2028; not in force in 2026 | gov-approved draft; `pending_reform` | 2026 uses 28 calendar days; 2028 fixture 22 working days; split rule disabled in the fixture (`OQ-LEGAL-12`); no silent switch |
| Sick leave | no approval; first 5 calendar days/episode employer; max 15/year; then CNAS | `sick_pay_split` config + CNAS source | 5/15 boundaries; year reset; Tier-0 one request = one episode, no adjacent merge, `starts_on` year attribution (`verify: true`, OQ-LEGAL-05); CNAS remainder; no approval row |
| Medical certificate | required for recorded state | `sick_pay_split` config / CNAS source | missing certificate → `needs_doc`; no diagnosis stored; accountant masked |
| Notice | 14 calendar days general; 1 month head of unit/deputy/chief accountant; 7 days to withdraw; art. 85(2) reduced terms open; counting convention uses the Tier-0 proposed default (`submitted + 1`, `+13 days`), `verify: true` (OQ-LEGAL-03/04) | art. 85; `15_POLICY_ENGINE` §15.2 | role-based general/management term; 7-day withdrawal; assert the proposed counting default and its `verify: true` marker; art. 85(2) null → `NOTICE_RULE_MISSING`; no invented duration; no auto-termination |
| Probation | max 6 months; unqualified max 30 calendar days; sick excluded; one per contract; clause required; seed default 3 months | art. 60 | 6-month boundary; sick pause; second probation rejected; missing clause rejected |
| Probation fail | employer order before expiry; no severance; no statutory notice; no obligation to motivate | art. 63(2) | order before expiry; no notice/severance; after expiry rejected |
| Compensation | all unused annual leaves; no 2-year cap; leave with subsequent termination allowed | art. 119(1), 119(2) | multiple years; no cap; payout days; leave-then-termination |
| Maternity | 126 (70+56); 140 complicated/twins; 182 3+ fetuses/multiple; partially paid parental until 3; unpaid 3–4; return notice 15 working days | art. 124, 126 | variants; date length; return notice; no double payment; trigger boundary and return-notice article are open (`OQ-LEGAL-02`) → select the configured variant, do not infer |
| Unpaid | ≤120 calendar days with consent; ≥14 calendar days/year for parents with 2+ children under 14 or a disabled child | art. 120 | 120 boundary; exception; consent; no statutory `time_off` |
| `time_off` | policy-only; no general statutory type | — | not presented as statutory; no balance unless policy configured; no legal citation invented |
| Service contract | civil contract, not CIM; out of scope | — | not offered as employment contract |
| Data minimization | no diagnosis; medical details HR/director only; accountant categories/pay only | AC-04/09, `08_NFR` | API/UI/log assertions; no medical text in exports |
| Legal config hygiene | every Tier-0 default has article + source; `verify: true` where open; pending reform separated | `03_POLICIES.yaml` sources; `10_ACCEPTANCE.md` | config lint; no invented values; citations resolve |

Worked examples to pin in tests (golden vectors live in `14_AVAILABILITY.md` /
`15_POLICY_ENGINE.md`; these are unit/acceptance vectors, not the seed state and not new law):

1. **Sick cap:** 10 employer-paid days already used in the year + 7-day episode → 5 employer
   + 2 CNAS (total 15 employer). A later episode in the same year → 0 employer, all CNAS.
   The calendar-year counter resets at the year boundary per the configured policy; a Dec–Jan
   episode allocation is an open question (`OQ-LEGAL-05`) and is not inferred by the test.
2. **Sick episode boundary:** a 5-day episode uses 5 employer days; a 6th day is CNAS even if
   the annual cap is not reached.
3. **Annual leave:** inclusive calendar days minus non-working holidays and transferred rest
   days; a holiday inside the range does not consume the 28-day entitlement.
4. **Notice:** the general notice period is 14 calendar days for a regular employee. The
   Tier-0 proposed counting convention starts the day after registration and ends after
   `+13 days`, then walks back to the latest working day (`15_POLICY_ENGINE` §15.2); it is
   `verify: true` (OQ-LEGAL-04). The test pins this engineering default and its open flag.
   The art. 85(2) reduced terms are null (OQ-LEGAL-03); the calculator returns
   `NOTICE_RULE_MISSING` rather than guessing.
5. **Maternity:** 126 days = 70 prenatal + 56 postnatal; 140 for complicated/twins; 182 for
   3+ fetuses/multiple. The test asserts the configured variant and the resulting end date.
6. **2028 reform:** the same request evaluated under the 2028 fixture uses 22 working days,
   records the new policy version, and can be replayed under the 2026 version without a code
   change.

---

## 13. Fault injection and resilience

All scenarios use `respx`, a fault-injecting LLM adapter, two DB sessions, and the virtual
clock; marked `fault_injection`; run in integration/acceptance and nightly.

| ID | Injection | Expected |
|---|---|---|
| FI-01 | HTTP connect/read timeout | retry (max 3, exponential + full jitter); then typed failure/DLQ |
| FI-02 | HTTP 500/502/503/504 | retry only transient; 4xx not retried |
| FI-03 | HTTP 429 with `Retry-After` | wait respected; retry; no hammering |
| FI-04 | LLM 5 consecutive failures | circuit opens 30 s; `circuit_state` metric; no further calls |
| FI-05 | Circuit open → flow continues | offline fallback typed result; UI degradation; deterministic core unaffected |
| FI-06 | Half-open probe success/failure | success closes; failure re-opens; only one probe |
| FI-07 | Retry exhaustion | documented error/DLQ; no duplicate effect |
| FI-08 | Duplicate outbox delivery | side effect once; event idempotent |
| FI-09 | Duplicate domain event | consumer ignores; counters unchanged |
| FI-10 | Outbox redelivery after crash | pending row processed once; batch ≤50 |
| FI-11 | Scheduler double-run / two instances | advisory lock → one run; job idempotent for date |
| FI-12 | Concurrent mutation, same version | one success, one 409; no lost update |
| FI-13 | Same idempotency key, same payload | stored response replayed; one effect |
| FI-14 | Same idempotency key, different payload | 409; no second effect |
| FI-15 | Idempotency TTL expiry (24 h) | treated as a new request |
| FI-16 | Duplicate agent confirmation | no second request; single-use token |
| FI-17 | DB statement timeout (5 s) / request timeout (60 s) | typed 503/timeout; retry policy; no partial commit |
| FI-18 | LLM concurrency >4 / outbox batch >50 | bulkhead queues; verified by test instrumentation |
| FI-19 | DB unavailable | `/readyz` 503; UI problem details; recovery |
| FI-20 | Document generation failure | queued/retried; document stays `draft`/queued; no broken file |

---

## 14. Idempotency and exactly-once effects

Scope: all mutating API endpoints and agent tools (`04_API.yaml`, `12_AGENT_TOOLS.yaml`).

| Mutation | Required behavior |
|---|---|
| `POST /me/requests`, `POST /me/sick`, `POST /me/resignation` | `Idempotency-Key` required; replay same response; no duplicate request/absence/offboarding |
| `POST /manager/requests/{id}/decide`, `POST /director/batch-sign` | one decision per version; duplicate replay; 409 on stale version |
| `POST /hr/interviews`, `/hr/scorecards`, `/hr/offers` | duplicate submission no duplicate entities; scorecard seal preserved |
| `POST /offers/{token}/accept` | one-time token; second accept 409; employee created once |
| `POST /hr/offboarding/{id}/tasks/{task}/complete` | idempotent task completion; no duplicate handover items |
| `PUT /admin/policies` | `If-Match` version; stale 409; idempotent retry; no duplicate version |
| `POST /agent/tools/{tool}` | `dry_run` no mutation; single-use confirm token; duplicate confirm no effect |
| `POST /demo/reset`, `/demo/clock`, `/demo/toggle-user/{id}` | idempotent key; no duplicate audit; demo-only |
| UI forms | hidden per-render key + CSRF; double-click/back button does not double-submit |

Tests: missing key (per API contract), same key, different payload, concurrent duplicates,
TTL, audit count, outbox count, DB row count, agent confirm replay. Exactly-once means one
business effect and one audit record, not merely one HTTP response.

---

## 15. i18n and plural tests

Locales: `ru`, `ro`, `en`; fallback `en`. Expected categories from `07_I18N.yaml` (Babel/CLDR):

| Value | RU | RO | EN |
|---|---|---|---|
| 1 | one | one | one |
| 2 | few | few | other |
| 5 | many | few | other |
| 19 | many | few | other |
| 20 | many | other | other |
| 101 | one | few | other |

Guard values: 0, 21, 111, 1.5 (plus negative formatting: absolute value, minus sign; never pass
negative to `plural_form`). Tests:

- catalogs parse as JSON for all three; `en` fallback; every used key exists in all catalogs;
  unused keys reported; placeholder sets identical;
- every plural key has the required categories (`one/few/many/other` for ru; `one/few/other`
  for ro; `one/other` for en), `other` mandatory;
- glossary exactness from `config/i18n/glossary.yaml`: RO legal terms:
  `concediu de odihnă anual`, `concediu medical`, `certificat medical`, `demisie`, `preaviz`,
  `încetare`, `ordin`, `pontaj`, `borderou`, `adeverință`, `concediu de maternitate`,
  `concediu parțial plătit pentru îngrijirea copilului`,
  `concediu suplimentar neplătit pentru îngrijirea copilului în vârstă de la 3 la 4 ani`,
  `zi de sărbătoare nelucrătoare`; forbidden synonyms fail lint;
- no hardcoded user-facing strings in templates/Python; UI `<html lang>` matches; dates
  `dd.MM.y`, timestamps `dd.MM.y HH:mm` `Europe/Chisinau`, ISO only in copyable technical
  fields; money with ISO code; week starts Monday;
- DOCX labels localized; legal text comes from templates, not LLM;
- I18N lint command: `uv run python -m staffloop.i18n.lint`.

---

## 16. Offline and degradation tests

- `OFFLINE=1` is the default for tests, demo, and compose; `LLM_PROVIDER=none`; no keys.
- Outbound HTTP is blocked at the client layer; `respx`/socket guard asserts zero calls; a
  deliberate attempt is blocked and logged (no secret, no prompt).
- NL intake → structured form; CV parse → manual profile form; summaries → deterministic
  template; inbox prioritisation → deterministic/heuristic; documents/exports unaffected;
  policy/balance/notice/compensation unaffected.
- UI banner `#banner-stack`; `/version` shows `offline: true`, `ai: disabled`; no provider
  error string surfaces; 502 → degradation notice, not user error.
- Circuit-open path uses the same fallback as offline.
- AI-mode tests use `FakeLLMAdapter` and golden files only; no live provider; `LOG_LLM=0`
  asserts prompts are not logged.
- AC-07 e2e runs the three flows + anchor with no keys and asserts no egress.

---

## 17. Security test plan

### 17.1 Authentication, session, CSRF

- login/logout; disabled account → 423; wrong credentials generic 401; throttling 429;
- session rotation on login; signed cookie `HttpOnly`, `SameSite=Lax`, `Secure` in prod-harness;
  idle timeout 60 min; fixation rejected; logout invalidates session;
- CSRF token required on every mutation; missing/invalid → 403; token bound to session;
- demo role switcher only when `DEMO_MODE=1`; inactive persona not selectable; switch
  invalidates the previous session and writes `session.switched`;
- no user enumeration in sign-in errors; no existence oracle in 404s.

### 17.2 Authorization, SoD, delegation, ABAC

- authorization matrix: every role × every route/tool (expected 200/403/404 per `13_RBAC`),
  run as parameterized integration tests;
- self-approval denied (manager cannot approve own request; employee cannot approve own leave);
- director's request routes to `owner`; HR's own request routes to director; absent approver
  fallback `manager.manager → director → owner`; delegation explicit with dates/scope;
- ABAC: manager limited to org-unit subtree; HR company-wide; accountant finance only;
  director company-wide; owner audit/policy override without day-to-day data;
- IDOR: request/document/dossier/trace of another employee → 404/403 without data leak;
- accountant cannot read medical details or certificate references; company calendar masks
  sick category; exports mask;
- candidate token limited to its offer; expiry/reuse rejected; no staff session created.

### 17.3 Input handling and injection

| Vector | Test |
|---|---|
| SQL injection | parameterized queries; payloads in filters/forms do not alter SQL; 4xx, no stack |
| XSS | Jinja autoescape; a narrow allow-list for the `safe` filter; script payload in name/comment/NL text rendered escaped |
| CSV formula injection | cells starting `=`, `+`, `-`, `@` are prefixed/escaped in `pontaj`/`borderou`; download opens as text |
| ZIP path traversal | dossier ZIP entries are relative, no `..`, no absolute paths; manifest matches |
| DOCX template injection | user fields are data, not Jinja; no evaluation; malicious field is inert |
| Filename/header injection | `Content-Disposition` filename sanitized; no CRLF |
| Upload (if present) | type/size limits; no macro execution; stored outside web root; virus-scan is Tier-1 |
| LLM prompt injection (CV/NL) | model output is data; citations required; server re-validates facts; no tool execution from model; no approval by LLM |
| Policy DSL | typed AST only; no `eval`; malicious fact/rule rejected by schema |

### 17.4 Secrets, PII, logs, UI

- gitleaks over the checked-out tree (`gitleaks dir .` in CI); no token/key/`.env`; `.env.example` only; secret rotation plan;
- logs: no names, e-mails, IDNP, medical details, prompts, or keys; JSON fields per `08_NFR`;
  error payloads no stack/SQL/paths; `request_id` present;
- PII: synthetic only; IDNP masked in UI; salary only in offer/CIM context; audit stores
  actor IDs, not medical text; LLM prompts redacted by default;
- telemetry: no external analytics/Sentry/CDN/fonts; OTel off; `/metrics` internal; no
  outbound except configured LLM in AI mode;
- security headers: CSP `default-src 'self'`, `frame-ancestors 'none'`, `nosniff`,
  `Referrer-Policy: no-referrer`; no inline script/style;
- demo endpoints: `DEMO_MODE=1` only, loopback-bound, CSRF + idempotency, owner/director only,
  no self-disable; disabled in prod-harness by default;
- rate limiting: light in-memory for demo; auth throttling; 429 with Retry-After.

### 17.5 Supply chain and scans

- `gitleaks dir . --redact --exit-code 1`;
- `uv run bandit -q -r src -x tests -ll`;
- `uv run semgrep scan --config=p/python --config=p/owasp-top-ten --metrics=off --error`;
- `trivy fs --scanners vuln,misconfig --severity HIGH,CRITICAL --exit-code 1 --ignore-unfixed .`;
- `uv export --frozen --no-emit-project --format requirements-txt -o /tmp/requirements.txt`
  then `uv run pip-audit -r /tmp/requirements.txt --strict --disable-pip`;
- `uv run cyclonedx-py environment -o sbom.cdx.json`;
- image scan (`trivy image`) on the release digest/nightly; base images pinned by digest;
  actions pinned by SHA;
- private Free/Pro repo caveat: CodeQL and GitHub secret scanning are unavailable without the
  add-on; gitleaks/bandit/semgrep/trivy/pip-audit/Dependabot are the Tier-0 substitutes. Do
  not claim CodeQL coverage unless the org has it.

### 17.6 OWASP Top 10 (2021) mapping

| Risk | Tests |
|---|---|
| A01 Broken access control | authz matrix, IDOR, SoD, ABAC, agent token scope |
| A02 Cryptographic failures | session signing, password hashing (if local auth), TLS/proxy note, no secrets at rest in repo |
| A03 Injection | SQL, XSS, CSV, ZIP, DOCX, policy DSL, prompt injection |
| A04 Insecure design | human-in-the-loop, two-phase tools, no auto-reject/terminate, idempotency |
| A05 Security misconfiguration | headers, demo-only endpoints, non-root/read-only container, no debug, no stack traces |
| A06 Vulnerable components | pip-audit, trivy, SBOM, pinned digests |
| A07 Auth failures | session/CSRF/throttling/disabled account/rotation |
| A08 Integrity failures | signed image/provenance (Tier-0 buildx attestation; cosign Tier-1), template hashes, audit chain |
| A09 Logging failures | structured logs, no PII, audit trail, metrics, request_id |
| A10 SSRF | no user-controlled outbound URL; LLM provider fixed; offline allow-list empty |

Security tests are `security`-marked and run in the security job/nightly; no scan result is
claimed until the command actually runs.

---

## 18. E2E scenario catalogue

| ID | Scenario | AC | Roles | Key assertions |
|---|---|---|---|---|
| E2E-01 | Sign in, role switch, disabled HR persona | AC-06/09 | all | session changes; disabled persona not selectable; audit `session.switched` |
| E2E-02 | Hire happy path | AC-01 | director (delegated HR), candidate | candidate hired; Employee/CIM/schedule/probation/accrual/checklist; calendar |
| E2E-03 | Blind scorecards + dissent | AC-01 | director/HR, interviewers | sealed until both; dissent visible; no leak |
| E2E-04 | Leave auto-approve + veto | AC-02 | employee, manager | `auto_approved`; trace; veto reverses and restores balance |
| E2E-05 | Leave conflict + 3 alternatives | AC-03 | employee, manager | 3 ranked cards; decide alternative; order/calendar |
| E2E-06 | Sick report + split | AC-04/14 | employee, accountant | no approval; 5/15 split; coverage alert; borderou; medical masked |
| E2E-07 | Offboarding + clock + revocation | AC-05 | employee, director | 14-day notice; compensation; checklist; clock +X; alumni; token revoked; cabinet read-only |
| E2E-08 | HR-disabled anchor, three flows | AC-06 | director (delegated) | HR disabled; all flows complete; delegated actor/rule |
| E2E-09 | Offline mode | AC-07 | employee | banner; form fallback; deterministic decision; no egress |
| E2E-10 | i18n switch + plurals | AC-08 | employee | ru/ro/en; exact glossary; plural forms; `<html lang>` |
| E2E-11 | Trace + audit verify | AC-10 | director, owner | policy version/facts/rules; hash chain OK; tamper test in integration |
| E2E-12 | Documents + dossier + exports | AC-11 | director, accountant | template version/SHA-256; manifest; CSV columns/pay codes |
| E2E-13 | Demo panel reset/clock/ledger | AC-06/07 | director | reset≤10 s; clock runs due jobs; counters match ledger |
| E2E-14 | SoD and accountant masking | AC-09 | manager, director, accountant | self-approval denied; director→owner; no medical details |
| E2E-15 | Accessibility smoke | AC-08/09 (support) | employee/manager | keyboard path; labels; focus; axe on P02/P03/P05/P08/P10/P15 |

Artifacts: trace, screenshot, video, compose logs, browser console; 7-day retention. E2E is
required on `main` and on PRs touching `src/**`, `templates/**`, `static/**`, `compose*.yml`,
`migrations/**`, `pyproject.toml`, `uv.lock`, `tests/e2e/**`; docs-only PRs skip and the
required gate job still succeeds deterministically.

---

## 19. CI execution and commands

Workflows (owned by T01/T14; Phase 0 does not create them):

| Workflow | Trigger | Jobs / checks |
|---|---|---|
| `ci.yml` | PR/push `main`, manual | lint, type, spec-lint, i18n-lint, unit, integration, acceptance, coverage, security |
| `e2e.yml` | PR code paths, push `main`, manual | compose up, migrate, seed, `pytest -m e2e --reruns 1`, artifacts, down |
| `nightly.yml` | schedule | mutation, dependency audit, e2e, trivy image |
| `release.yml` | tag `v*` | buildx → private GHCR, SBOM/provenance, checksums, release assets |

Local commands (from `docs/engineering/TESTING.md`):

```bash
make bootstrap
make lint
make type
make test-unit
make test-integration
make test-acceptance
make test-contract
make test-e2e
make coverage
make spec
make i18n
make security
make verify
make verify-full
```

Raw equivalents for a clean run:

```bash
uv sync --frozen --all-extras
uv run ruff format --check .
uv run ruff check .
uv run lint-imports
uv run mypy --strict src/staffloop/domain src/staffloop/application
uv run pytest -m unit
uv run pytest -m integration
uv run pytest -m acceptance
uv run pytest -m contract
OFFLINE=1 uv run pytest -m e2e --reruns 1
python3 tools/spec_lint.py
uv run python -m staffloop.i18n.lint
```

CI characteristics:

- Python 3.12, uv cache, Postgres 16 service, `uv sync --frozen`, `alembic upgrade head`;
- jobs have `timeout-minutes` and workflow-level `concurrency`; `ci.yml` target <8 min warm;
- action pins by SHA; minimal `permissions`; no `pull_request_target`; secrets only in
  protected Environments; no LLM keys in CI;
- required checks: lint, type, unit, integration, acceptance, coverage, spec-lint, i18n-lint,
  security, e2e; branch up to date; conversation resolution; no force push; no direct `main`;
- artifacts: coverage XML/HTML, JUnit, e2e traces/screenshots/video/logs, SARIF, SBOM; 7 days;
- public repo: CodeQL/secret scanning are available on the public Free plan; Actions minutes Free
  2,000/month; path filters/concurrency/cache; private GHCR requires `read:packages` for the
  reviewer;
- no secret or `.env` in logs; `gitleaks` runs on checked-out content, not only the diff.

Phase 0 has no application tests; only the spec lint (§22) runs.

---

## 20. Flaky-test policy

- Unit, integration, acceptance: **no retries**. A flaky test is a defect.
- E2E: at most one retry (`--reruns 1`), visible in the report; the underlying pattern must be
  fixed.
- Quarantine requires a linked issue, `flaky` label, exact failing command, owner; time-box
  **3 days**; no silent `skip`/`xfail`.
- No `time.sleep`, wall-clock assertions, ordering assumptions, shared mutable fixtures, or
  network access in tests. Use explicit UI states and the virtual clock.
- Nightly failures triaged the next working day; mutation/e2e failures are not ignored
  because they are non-blocking.
- Test isolation: per-worker schema, transaction rollback, deterministic ids, no global state.
- The demo recording harness sets `retries=0` (a recording take is invalid on failure); this
  is separate from CI e2e retries.

---

## 21. Mutation testing (Tier-1)

- Tool: `mutmut` on `src/staffloop/domain`; nightly only; not a merge gate.
- Command: `uv run mutmut run --paths-to-mutate src/staffloop/domain` with the unit suite.
- Target: **≥70%** mutation score in `domain`; survivors triaged and either killed by a test
  or documented as equivalent.
- Report mutation score/survivors; never lower coverage thresholds to compensate.
- Mutation is Tier-1 and may be cut by the cut-list; its absence is not a coverage-gate
  violation, but it must not be claimed as run.

---

## 22. Phase 0 validation and lint

Phase 0 validates the package, not an application:

```bash
python3 tools/spec_lint.py
python3 -c "import yaml, pathlib; [yaml.safe_load(p.read_text()) for p in pathlib.Path('.').rglob('*.yml')]"
grep -R "^Feature: AC-" specs/features | wc -l
grep -R -E "^[[:space:]]*Scenario" specs/features | wc -l
```

Expected checks:

| Check | Expected |
|---|---|
| Required SPEC files | 00–19 present; 17/18/19 included |
| YAML parse | every `.yml/.yaml` parses; 2-space indent; no tabs |
| AC ↔ feature ↔ task | 16 AC, 16 features, ≥1 scenario each, every AC in a task |
| Canonical tables | every canonical table in `00_INDEX.md`/`02_DOMAIN.yaml` present in `11_DATA_MODEL.sql` |
| Canonical routes | every baseline route in `04_API.yaml` once |
| Agent tools | 15 tools; mutating tools `two_phase: true` |
| RBAC roles | 6 roles, SoD/delegation cases |
| Glossary | ≥30 terms; exact RO legal terms |
| Legal sources | every `verify: true` has a source; no invented values |
| No app code | no `src/`, `tests/`, `Dockerfile`, `compose*.yml`, workflows, migrations, Makefile |
| Git hygiene | no `.env`, secrets, internal work dirs, chat export, build artifacts |
| Demo script | timecodes sum ≤115 s; every shot has route/seed; gates string matches |
| Doc format | UTF-8, LF, final newline, no trailing whitespace, no placeholders except allowed |

The lint script is owned by the lead/W7 (`tools/spec_lint.py`). Feature files indent their
`Scenario` lines, so the literal `^Scenario` grep in `docs/engineering/TESTING.md` reports 0;
use the whitespace-tolerant command above. No application test, scan, or deployment is claimed
as executed in Phase 0.

### 22.1 Validation performed for this document (Phase 0)

| Check | Method | Result |
|---|---|---|
| Coverage gate strings | text comparison with `00_INDEX.md`/`TESTING.md` | PASS: 90/80/85/all AC |
| AC-01–AC-16 present | text scan | PASS: 16/16 mapped |
| Feature names | match `10_ACCEPTANCE.md` | PASS |
| Legal values/sources | compared with `03_POLICIES.yaml`, `10_ACCEPTANCE.md`, and the locked legal table | PASS; no new legal values |
| CI commands | match `docs/engineering/TESTING.md` / `CI_CD.md` | PASS |
| No application code/workflows created | file list | PASS (W6 writes only SPEC 17–19) |
| Feature count | 16 files / 66 scenarios (whitespace-tolerant grep) | PASS |
| YAML parse | every `.yml`/`.yaml` parses (15 files at the last run) | PASS |
| `python3 tools/spec_lint.py` | 2026-12-11 run | PASS: 0 errors, 0 warnings |
| Demo timecodes | parsed scene and shot tables | 11 scenes; every shot sum equals its scene; total 108.000 s ≤115 |
| Demo routes | parsed `04_API.yaml` paths | all 29 route tokens resolve; no invented route |

---

## 23. Exit criteria (Phase 1 DoD for testing)

1. `make verify` green from a clean checkout: lint, type, unit, integration, acceptance,
   coverage 90/80/85, spec lint, i18n lint, security.
2. All 16 AC features pass with no skips/xfails; e2e covers AC-01/02/03/05/06/07/08 and the
   demo-critical UI.
3. Branch coverage gates meet or exceed the thresholds; ratchet not weakened.
4. Idempotency, fault-injection, outbox/DLQ, scheduler, and optimistic-locking suites pass.
5. Security scans have no unresolved high/critical findings; no secrets/PII/telemetry.
6. Offline run (no keys) passes all three flows + anchor; no outbound calls.
7. i18n lint passes; plural/glossary fixtures pass; DOCX contract passes.
8. Artifacts are retained and linked in the PR evidence; no live LLM in CI.
9. Prod smoke, backup/restore, and compose health are verified in T13/T14 (not Phase 0).

---

## 24. Open items and assumptions

| Item | Owner | Impact |
|---|---|---|
| `tools/spec_lint.py` | Lead/W7 | Present; 0 errors at the last Phase 0 run |
| Exact feature scenario counts | W7 (`specs/features/`) | 16 features / 66 scenarios present; one feature per AC is fixed |
| 2026 holiday/Easter config values | W1 | `config/calendars/md-2026.yaml` is the runtime source; the golden vector is cross-checked against `14_AVAILABILITY.md` §5.1 and an independent calculation |
| Ledger field names | W3 `04_API.yaml` | Resolved: `automation_decisions`, `human_decisions`, `human_touches`, `estimated_hr_hours_saved` |
| UI `data-testid` set | W5/T14 | E2E/recording stability; roles/names preferred |
| Mutation score target | Tier-1 | 70% target, non-gating; may be cut |
| Notice counting convention / art. 85(2) | W1 (`03_POLICIES`, OQ-LEGAL-03/04) | Tier-0 uses the proposed `submitted + 1` / `+13 days` default (`verify: true`); art. 85(2) fails closed until configured |
| Maternity variant trigger / return-notice article | W1 (`OQ-LEGAL-02`) | AC-16 asserts the selected variant and days; the trigger boundary remains open |
| Hram / 2026 transfers | W1 (`OQ-LEGAL-07/08`) | AC-13 accepts empty/`verify: true`; no invented date |
| Sick episode definition / year boundary | W1 (`OQ-LEGAL-05`) | AC-04/14 use the configured episode rule; boundary remains open |
| A11y scan gating | T14 | Target WCAG 2.1 AA on demo-critical pages; decide required vs advisory |
| Public repo plan | Owner | Enable CodeQL/secret scanning; gitleaks remains |
