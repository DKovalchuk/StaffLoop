# DDD-lite architecture (StaffLoop)

Status: normative engineering guide. Pattern vocabulary and enforcement are in
[`PATTERNS.md`](PATTERNS.md). The domain model itself is normative in
[`SPEC/02_DOMAIN.yaml`](../../SPEC/02_DOMAIN.yaml); this document explains how the code is
organised and which dependencies are allowed.

## 1. Shape

StaffLoop is a **modular monolith** with six bounded contexts and a shared platform layer.
There are no microservices, no CQRS read models, and no event sourcing. Domain events,
transactional outbox, and an append-only audit trail are used for integration and
traceability, not as a source of truth.

```text
interfaces (FastAPI, Jinja/HTMX, CLI)
    |
application (use cases, commands, ports, unit of work)
    |
domain (entities, value objects, invariants, domain events, policies)
    ^
infrastructure (SQLAlchemy, Postgres, LLM, DOCX, outbox, clock, resilience)
    ^
bootstrap (configuration, DI container, app factory, scheduler)
```

The dependency rule is inward-only:

- `domain` imports the Python standard library only. No Pydantic, SQLAlchemy, FastAPI,
  httpx, structlog, Babel, or vendor SDKs.
- `application` imports `domain`, its own ports, and the standard library. It does not import
  `infrastructure`, `interfaces`, or `bootstrap`.
- `infrastructure` implements ports; it may import `domain` and `application` port
  definitions. It does not import `interfaces`.
- `interfaces` imports `application` and `domain` DTOs; it does not import `infrastructure`
  implementations directly. FastAPI dependencies resolve ports through the container.
- `bootstrap` may import everything and is the only place where implementations are wired.
- Cross-context calls go through an application port or a domain event. No context imports
  another context's repositories or ORM models.

Enforcement: `import-linter` in the `lint` CI job. Contracts:

- `domain` must not import `application`, `infrastructure`, `interfaces`, `bootstrap`.
- `application` must not import `infrastructure`, `interfaces`, `bootstrap`.
- `infrastructure` must not import `interfaces`, `bootstrap`.
- `interfaces` must not import `bootstrap`.
- Business contexts are independent at domain level; shared types live in
  `staffloop.domain.shared`.

## 2. Module layout

```text
src/staffloop/
  domain/
    shared/            # ids, DateRange, Days, Hours, Money, Clock port, errors
    identity/          # User, AgentToken, DelegationRule
    people/            # Person, Employee, EmploymentContract, WorkSchedule
    absences/          # LeaveRequest, LeaveBalance, ApprovalPolicy, Absence
    availability/      # pure calendar/schedule/coverage/blackout/conflict DTOs and calculators
    hiring/            # Requisition, Candidate, Interview, Scorecard, Offer
    offboarding/       # OffboardingCase, LifecycleTask
    documents/         # Document, DocumentTemplate (metadata only)
  application/
    identity/          # login, logout, session, delegation use cases
    people/            # hire, contract, schedule use cases
    absences/          # submit/decide/materialize, balances, availability
    hiring/            # requisition, interview, scorecard, offer use cases
    offboarding/       # initiate, handover, settle, revoke, archive
    documents/         # generate, render, dossier, exports
    ports/             # repositories, unit of work, LLM, DOCX, clock, events
  infrastructure/
    db/                # SQLAlchemy tables, mappers, repositories, UoW
    llm/               # provider adapter, fake, offline fallback, schemas
    docx/              # docxtpl renderer, template registry, hashing
    outbox/            # publisher, dispatcher, DLQ
    resilience/        # retry, circuit breaker, timeout helpers
    clock/             # system and virtual clock implementations
    audit/             # hash chain, verification
  interfaces/
    api/               # FastAPI routers, RFC 7807 errors, dependencies
    web/               # Jinja templates, HTMX partials, static
    cli/               # operational commands (outbox, audit, demo)
  bootstrap/           # settings, container, app factory, scheduler
migrations/            # Alembic revisions and environment
```

`availability` is a domain-service package, not a bounded context and not a table owner:
Absences and People consume it with read-model DTOs. Its `WorkSchedule` is a snapshot of the
People aggregate (the aggregate and its repository stay in `domain/people` and
`infrastructure/db`); its `CoverageEmployeeStatus` is a read-model mirror of the People
lifecycle status, mapped at the read port so the dependency rule holds.

Package path `src/staffloop` is the coverage source. `bootstrap`, `migrations`,
`interfaces/web/templates`, and `__main__.py` are excluded from coverage with a reason;
nothing else is excluded by default.

## 3. Bounded contexts

| Context | Responsibility | Aggregate roots | Owned tables |
|---|---|---|---|
| Identity & Access | people, accounts, identities, sessions, agent tokens, delegation | User, AgentToken, DelegationRule | `people`, `users`, `auth_identities`, `local_credentials`, `user_sessions`, `agent_tokens`, `agent_token_scopes`, `delegation_rules` |
| People & Contracts | organisation, people, employees, contracts, schedules | Employee | `organizations`, `org_units`, `positions`, `people`, `employees`, `employment_contracts`, `work_schedules` |
| Absences | calendars, balances, requests, approvals, absences, policy evaluation | LeaveRequest, LeaveBalance, ApprovalPolicy | `holiday_calendars`, `absence_types`, `leave_balances`, `accrual_rules`, `coverage_requirements`, `blackout_periods`, `approval_policies`, `policy_rules`, `notice_rules`, `compensation_rules`, `requests`, `approvals`, `absences`, `decision_traces` |
| Hiring | requisitions, candidates, interviews, scorecards, offers | Candidate/Offer, Requisition | `requisitions`, `candidates`, `interviews`, `scorecards`, `offers` |
| Offboarding | notice, handover, settlement, access revocation, alumni | OffboardingCase | `offboarding_cases`, `lifecycle_tasks`, `payroll_export_rows` |
| Documents & Notifications | templates, generated documents, notifications | Document | `documents`, `document_templates`, `notifications` |
| Administration | configurable roles, permissions, assignments, reference labels, dictionaries | Role, UserRoleAssignment, ReferenceLabel | `roles`, `permissions`, `role_permissions`, `user_role_assignments`, `reference_namespaces`, `reference_labels`, `locales` |

Cross-cutting platform tables are not a business context: `events`, `audit_logs`,
`idempotency_keys`, `outbox_events`, `dead_letter_events`, `demo_state`, `reference_namespaces`.
They are owned by shared infrastructure and exposed through ports. `demo_state` is written only
by the demo module and read by the virtual clock. `locales` and `reference_labels` are
configuration data owned by the `administration` context and read through a cache/port.

Context relationships:

- Absences reads employee, contract, schedule, and org-unit facts through a read port; it
  does not import the People context internals.
- Hiring creates an Employee through a People application use case after an Offer is
  accepted. The two aggregates are never mutated in one domain transaction; the use case
  coordinates them and the outbox makes the result observable.
- Offboarding reads Absences data (pending requests, leave balance) through a port and
  requests cancellation/reassignment through Absences use cases.
- Documents consumes domain events and reads snapshots through query ports; it never writes
  to another context's tables.
- Identity & Access is used by interfaces and application use cases; it does not depend on
  business contexts.

## 4. Aggregates and invariants

Invariants live inside aggregate methods. Application services may coordinate aggregates but
may not re-implement or bypass an invariant.

### Employee

- Statuses: `active`, `on_leave`, `leaving`, `terminated`, `alumni`; transitions follow
  `SPEC/02_DOMAIN.yaml`.
- Exactly one active employment contract at a time; a contract has a start date and a
  probation clause when probation applies.
- A terminated employee can never return to `active`; a rehire creates a new Employee.
- Termination is allowed only when the linked OffboardingCase is `settled` (or the legacy
  import path is explicitly marked). The application use case enforces the cross-aggregate
  rule; the Employee method enforces the state transition itself.
- Optimistic locking via `version`.

### LeaveRequest

- Statuses: `draft`, `submitted`, `auto_approved`, `pending_manager`, `pending_director`,
  `needs_doc`, `approved`, `rejected`, `cancelled`, `materialized`, `recorded`, `closed`,
  `vetoed`.
- Only a `draft` may be edited. Submission freezes dates, absence type, and the requester.
- A request is materialized at most once; materialization emits one event and creates one
  absence.
- Rejection, cancellation, and veto release any reservation exactly once.
- Sick leave is recorded without an approval transition; it still produces an absence, a
  split, and a trace.

### LeaveBalance

- One balance per employee, absence type, and calendar year (or the configured accrual
  period). `available = accrued - reserved - used`; `available` never becomes negative.
- Reservation and release are idempotent under the request ID.
- Balance changes are versioned; a stale write is a concurrency conflict.

### Candidate / Offer

- Candidate statuses: `applied`, `screening`, `interview`, `decision`, `offer_sent`,
  `offer_accepted`, `hired`, `rejected`.
- At most one active Offer per Candidate. Offer statuses: `draft`, `sent`, `accepted`,
  `declined`, `expired`.
- An Offer can be accepted only from `sent` and only before its expiry instant.
- Acceptance is idempotent: the same acceptance token returns the same result and creates
  at most one Employee.
- No automatic rejection. A human decision records the reason.

### OffboardingCase

- Statuses: `initiated`, `notice_running`, `handover`, `settled`, `terminated`, `archived`.
- Notice and last working day are computed by the policy engine and stored.
- Settlement requires the compensation calculation and the checklist to be complete for
  blocking tasks.
- Access revocation happens on the last working day, not before; pending requests are
  cancelled or reassigned.
- Archiving requires `terminated` and a completed audit entry.

### ApprovalPolicy

- Immutable once effective. A change is a new version with `effective_from`.
- Exactly one version of a policy key is active for a given evaluation instant; selection is
  deterministic in `Europe/Chisinau`.
- Rules are a typed AST (`all`, `any`, `not`, comparisons); no `eval`, no string code.
- A decision trace stores the policy version and the facts snapshot used.

Supporting aggregate roots: Requisition, Interview, Scorecard, Document, Notification. They
keep their own invariants and are not mutated by another context's repository. A Scorecard
is immutable after submission; one interviewer submits at most one scorecard per interview;
scorecard content is not visible to another interviewer before both are submitted (read
policy enforced in the application query layer).

## 5. Value objects

Immutable, validated at construction, comparable by value:

- `DateRange` — inclusive start/end dates; date-only; rejects reversed ranges; provides
  intersection, length in calendar days, and iteration.
- `Days` — `Decimal` count with unit `calendar_days`, `working_days`, or `hours`; arithmetic
  only within the same unit; rejects negative for leave consumption.
- `Hours` — `Decimal` hours; used for hourly schedules and FTE calculations.
- `Money` — `Decimal` amount plus explicit currency; the demo uses MDL; no float.
- `EmployeeId`, `RequestId`, `CandidateId`, `DocumentId` — typed UUID wrappers.
- `PolicyVersion`, `TemplateVersion` — version strings or integers defined by the spec.
- `ContentHash` — lowercase SHA-256 hex string; validated length and charset.
- `IdempotencyKey` — non-empty, bounded length, opaque string.
- `ActorId` — user or agent-token principal; never a display name.

All instants are timezone-aware UTC in storage; all date-only values are `date`. The
business timezone is `Europe/Chisinau`; conversions happen at the boundary.

## 6. Factories, not setters

- Aggregates expose named factory methods such as `Employee.hire`, `LeaveRequest.submit`,
  `LeaveBalance.accrue`, `Offer.send`, `Offer.accept`, and `OffboardingCase.initiate`.
- No public attribute setters. State changes are intention-revealing methods that validate
  the transition and raise a typed domain error on violation.
- Reconstitution from persistence uses a dedicated `from_state` factory that validates the
  stored state without re-emitting events.
- Constructors do not perform I/O and do not read the clock; the instant is passed in.

## 7. Domain events

Every state change that other parts of the system care about emits a domain event. The
envelope is:

| Field | Meaning |
|---|---|
| `event_id` | UUID, unique, used for consumer idempotency |
| `event_type` | past-tense name, for example `LeaveRequestApproved` |
| `event_version` | integer schema version |
| `occurred_at` | timezone-aware instant from `Clock.now()` |
| `aggregate_type` | aggregate root name |
| `aggregate_id` | UUID |
| `aggregate_version` | optimistic-lock version after the change |
| `actor_id` | user or agent-token principal |
| `trace_id` | request/trace correlation |
| `payload` | JSON object with the event-specific fields |

Representative events: `EmployeeHired`, `EmployeeTerminated`, `LeaveRequestSubmitted`,
`LeaveRequestDecided`, `LeaveRequestMaterialized`, `LeaveRequestCancelled`,
`LeaveBalanceAccrued`, `LeaveBalanceReserved`, `LeaveBalanceReleased`,
`CandidateStageChanged`, `ScorecardSubmitted`, `OfferSent`, `OfferAccepted`,
`OffboardingInitiated`, `OffboardingSettled`, `AccessRevoked`, `DocumentGenerated`,
`NotificationQueued`.

Rules:

- Aggregates record events; they do not publish them. The unit of work collects events.
- The application service appends events to the outbox in the same database transaction as
  the state change. No event is published before commit.
- Consumers are idempotent by `event_id`; duplicate delivery must not duplicate a side
  effect.
- Event payloads are additive; removing or renaming a field is a breaking change with an
  `event_version` bump.
- Events are not a source of truth. Rebuilding state from events is not a supported mode.

## 8. Repositories and unit of work

- One repository per aggregate root, defined as a port in
  `application/ports/repositories.py`.
- Repositories accept and return aggregates, never ORM rows, query builders, or detached
  dictionaries.
- Read-only screens may use explicit query services that return DTOs; they never mutate and
  never expose ORM models to templates.
- The unit of work exposes the repositories used by one use case, `commit()`, `rollback()`,
  and `collect_events()`. One use case is one transaction.
- The repository update checks the expected `version` and raises `ConcurrencyConflict` on a
  stale write. There is no silent last-write-wins.
- Nested transactions are not exposed to application code. Tests may use savepoints.

## 9. Persistence mapping

- Domain objects are plain dataclasses. Core aggregates use explicit persistence mappers in
  `infrastructure/db/mappers/`: `to_domain(row, related_rows)` and `to_row(aggregate)`.
- SQLAlchemy `Table` definitions live in `infrastructure/db/tables/`. The domain never
  imports them.
- No lazy loading and no implicit queries during mapping. A repository loads the aggregate
  graph it needs with explicit selects.
- Reference data (holiday calendars, absence types, i18n catalogs) may be mapped with
  SQLAlchemy ORM models directly, provided it does not leak into the domain.
- Mapper tests round-trip every core aggregate: domain to row to domain must preserve
  identity, version, and invariant-relevant fields.
- Table and column names follow `SPEC/11_DATA_MODEL.sql`: snake_case plural tables,
  snake_case columns, `text` plus `CHECK` for enums, UUID primary keys, `timestamptz` for
  instants, `date` for date-only values, `numeric` for money and days, `version` integer for
  optimistic locking.

## 10. Anti-corruption layers

- **LLM.** The port accepts a typed request and returns a typed result with citations for
  CV claims. Vendor SDK types never cross the adapter. The adapter validates structured
  output, enforces the timeout, applies retry/circuit-breaker policy, and falls back to the
  offline result. The domain never sees prompts, model names, or token counts.
- **DOCX.** The port receives a template key, locale, version, and a flat field map; it
  returns bytes, a content hash, and the template version. Template rendering errors are
  translated into a document-generation error; a partial file is never stored.
- **External HTTP.** Each adapter has its own timeout, retry classification, and error
  translation. No generic HTTP client is passed into the application layer.
- **Bootstrap.** Configuration and DI live outside the domain. Application code receives
  ports, never concrete adapters or settings objects.

## 11. Testing by layer

| Layer | Test style | Database | Clock |
|---|---|---|---|
| domain | pure unit, property-based with Hypothesis | no | fixed instant |
| application | use cases with fake repositories and fake ports | no | fixed instant |
| infrastructure | integration against PostgreSQL 16 | yes | fixed instant |
| interfaces | API contract and acceptance tests | yes | virtual clock |
| web | Playwright e2e against seeded compose | yes | virtual clock |

Domain tests do not instantiate FastAPI, SQLAlchemy, or the LLM adapter. Integration tests
use a real Postgres schema per xdist worker and roll back transactions. Acceptance tests
bind Gherkin to the API/application level, not to HTML selectors.

## 12. Anti-patterns

Do not introduce:

- an anaemic domain with logic in services that mutate public attributes;
- a generic `Repository[T]` with arbitrary query strings;
- ORM models used as domain entities or Pydantic models used as aggregates;
- domain services that perform I/O, read the clock, or call the LLM;
- cross-context repository calls or cross-context ORM joins inside a domain method;
- lazy loading outside the unit of work;
- public setters, static mutable caches, or module-level singletons for business state;
- business rules in FastAPI routers, Jinja templates, or SQL triggers;
- `eval`, `exec`, dynamic imports, or rule strings interpreted as Python;
- one transaction spanning unrelated aggregates with no compensating action;
- event handlers that assume exactly-once delivery;
- CQRS projections, event sourcing, sagas, or microservices for this scope.

## 13. Review checklist

- The change stays inside one context, or the cross-context call goes through a port/event.
- Invariants are enforced in the aggregate, not only in the router or DB check.
- No new setters; factories and intention-revealing methods are used.
- The unit of work commits once and appends outbox events in the same transaction.
- The mapper round-trip test covers new persisted fields.
- Import-linter and domain-purity tests pass.
- New decision paths write a `DecisionTrace`; new state changes emit an `Event`.
- No PII, secrets, or vendor types leak into the domain.
