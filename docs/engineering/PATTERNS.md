# Architecture and code patterns (StaffLoop)

Status: normative for Phase 1 and later. Version 1.0, 2026-12-12.
Companion to [`DDD.md`](DDD.md); the specification remains the source of truth.

This file fixes the pattern vocabulary for the codebase. "Use best practices" is not a
requirement an agent can satisfy or a reviewer can check; the rules below are. A pattern is
named here only if the project uses it or explicitly rejects it.

## 1. Principles

| # | Principle | Consequence in code |
|---|---|---|
| P1 | Inward dependencies | `domain` imports the standard library only; see §5 |
| P2 | Explicit boundaries | Every crossing of a context or process boundary is a port or an event |
| P3 | Composition root | Only `bootstrap` constructs concrete adapters; nothing else news up an adapter |
| P4 | One use case, one transaction | One public method, one `UnitOfWork` scope, one commit |
| P5 | Tell, don't ask | Aggregates expose intention-revealing methods; no public setters |
| P6 | Immutable by default | Value objects and commands are frozen; collections are copied on input |
| P7 | Fail fast, fail typed | Raise a typed domain/application error; never return `None` to mean "denied" |
| P8 | No hidden I/O | Domain and application code receive `Clock`, timeouts, and ports; they never touch the network, filesystem, or wall clock |
| P9 | Constructor injection | Dependencies are required constructor arguments; no service locator, global container, or import-time singleton |
| P10 | YAGNI with a witness | Add an abstraction when a second implementation, a test fake, or a second use case exists; not "just in case" |
| P11 | Behaviour over structure | Tests assert observable behaviour and invariants, not private methods or call order |

## 2. Pattern catalogue

| Layer | Pattern | Use for | Not for |
|---|---|---|---|
| Domain | Entity + Aggregate root | consistency boundary, invariants | every table row |
| Domain | Value object | ids, dates, money, days, hashes | mutable records |
| Domain | Factory method / `reconstitute` | creation with invariants / loading from storage | constructors with I/O |
| Domain | Domain event | "something happened" for other contexts | in-process calls inside one aggregate |
| Domain | Specification | composable, pure eligibility predicates | policy-as-data evaluation (engine owns that) |
| Domain | Domain service | a rule spanning aggregates, still pure | I/O, orchestration |
| Application | Use case (command handler) | one business action per class | CRUD passthrough |
| Application | Command / query DTO | input at the use-case boundary | ORM rows or Pydantic models leaking inward |
| Application | Port | repository, UoW, clock, LLM, documents, notifications | concrete adapters |
| Application | Unit of Work | transaction + repository access + event collection | per-repository commits |
| Application | Idempotency guard | every mutation | reads |
| Application | Query service | read models for screens and exports | domain behaviour |
| Infrastructure | Adapter | implement one port | business rules |
| Infrastructure | Data mapper | explicit row ↔ aggregate translation | ORM entity as aggregate |
| Infrastructure | Provider / factory | select an adapter family (LLM, offline fake) | hidden global state |
| Infrastructure | Decorator | timeout, retry, circuit breaker, logging | business logic |
| Interfaces | Thin router / controller | HTTP validation, auth, mapping to use case | rules, SQL, transactions |
| Interfaces | Dependency provider | FastAPI `Depends`, request-scoped wiring | service locator |
| Bootstrap | Composition root | build settings, engine, container, app | business logic |

## 3. Domain layer

### 3.1 Aggregates

```python
@dataclass(eq=False)
class LeaveRequest(AggregateRoot[RequestId]):
    employee_id: EmployeeId
    period: DateRange
    status: RequestStatus
    version: int

    @classmethod
    def submit(
        cls,
        *,
        request_id: RequestId,
        employee_id: EmployeeId,
        period: DateRange,
        now: datetime,
        actor: ActorId,
    ) -> "LeaveRequest":
        if period.length_days <= 0:
            raise InvariantViolation("leave.period.empty")
        request = cls(request_id, employee_id, period, RequestStatus.SUBMITTED, version=0)
        request.record(LeaveRequestSubmitted(...))
        return request
```

Rules:

- Identity is a typed id, never a bare `str` inside the domain.
- `version` is owned by the aggregate and incremented on each mutation; the repository
  checks it.
- Events are recorded on the aggregate, exposed by `pull_events()`, and cleared by it.
- `reconstitute(...)` rebuilds state from a snapshot and does not emit events.
- An invalid transition raises a typed error with a stable code (used by i18n and the API).

### 3.2 Value objects

Frozen dataclasses that validate in `__post_init__`. Equality by value, no identity, no
setters. Examples: `DateRange`, `Days`, `Money`, `ContentHash`, `EmployeeId`.

### 3.3 Repositories

A repository port is per aggregate root and speaks domain objects:

```python
class LeaveRequestRepository(Protocol):
    def get(self, request_id: RequestId) -> LeaveRequest | None: ...
    def add(self, request: LeaveRequest) -> None: ...
    def save(self, request: LeaveRequest, *, expected_version: int) -> None: ...
```

No `find_by_*` query DSL, no SQL strings, no pagination in the repository. Screens and
exports use query services that return DTOs; they never mutate and never expose ORM rows.

### 3.4 Specifications and policies

- A **specification** is a pure predicate over already-loaded facts, composable with
  `&`, `|`, `~`. Use it when a rule is reused by validation and by a query.
- Approval/eligibility **policy is data** (`SPEC/03_POLICIES.yaml`) evaluated by the typed
  AST engine. Do not encode legal rules as Python subclasses of a strategy hierarchy; the
  engine owns versioning, effective dating, and `DecisionTrace`.
- A domain service is stateless and pure. If it needs a repository, it is an application
  service, not a domain service.

## 4. Application layer

### 4.1 Use cases

```python
class SubmitLeaveRequest:
    def __init__(self, uow: UnitOfWork, clock: Clock, policies: PolicyEngine) -> None: ...

    def execute(self, command: SubmitLeaveRequestCommand) -> LeaveRequestResult:
        with self._uow as uow:
            request = LeaveRequest.submit(..., now=self._clock.now())
            uow.leave_requests.add(request)
            uow.commit()
        return LeaveRequestResult.from_aggregate(request)
```

Rules:

- One class, one `execute`, one transaction. The class name is a verb phrase; avoid vague
  `LeaveService`, `RequestManager`, `Processor`.
- Validate input shape at the interface; validate cross-aggregate preconditions in the use
  case; validate invariants in the aggregate.
- Audit, event, and outbox writes happen inside the same transaction.
- Return a result DTO, not an aggregate, to interfaces. Interfaces map it to HTTP.
- Raise application errors for orchestration failures; translate domain errors at the
  boundary.

### 4.2 Ports

Ports are `Protocol` classes in `application/ports/`, one module per concern. A port method
name is a business verb (`reserve`, `publish`, `verify`), never `execute_sql` or
`call_api`. Every adapter dependency (DB, clock, LLM, DOCX, mail) is a port.

### 4.3 Unit of Work

- Owns the session and the repositories for one use case.
- `commit()` writes state, outbox rows, events, and audit entries atomically.
- `rollback()` is safe to call twice.
- No nested transactions; tests may use savepoints.
- Repositories never commit.

### 4.4 Idempotency and outbox

Every mutating use case accepts an `IdempotencyKey`. The guard stores the request hash and
the stored response; the same key with a different hash is a conflict. Outbox rows are
inserted in the same transaction as the state change; the dispatcher is the only publisher.

## 5. Infrastructure layer

- One adapter per port, named after the technology: `SqlLeaveRequestRepository`,
  `DocxTemplateRenderer`, `OpenAiCompatibleLlm`, `SqlAuditLog`.
- **Data mapper** is explicit: `to_domain(row)`, `to_row(aggregate)`, with a round-trip
  test per aggregate. ORM entities never leave this layer.
- Repositories load the aggregate graph with explicit selects; no lazy loading.
- A save uses optimistic locking:

```sql
UPDATE leave_requests SET ..., version = version + 1
WHERE id = :id AND version = :expected_version
```

Zero rows updated means `ConcurrencyConflict`; never last-write-wins.

- **Providers**: the LLM port has an offline deterministic provider and one
  OpenAI-compatible provider. Selection happens in bootstrap from settings, never inside
  the use case.
- **Resilience** is a decorator around the adapter call: connect/read timeout, retry only
  transient errors (max three, full jitter), circuit breaker, and a typed failure. No retry
  of validation, auth, or 4xx errors.
- The virtual clock adapter reads `demo_state`; the system clock adapter is the only place
  that reads the wall clock.

## 6. Interfaces layer

- Routers validate with Pydantic schemas, enforce authentication/authorization, call one
  use case, and map the result. No SQL, no rules, no transactions.
- Map domain/application errors to RFC 7807 problem details in one place; the error code is
  stable and translated.
- Jinja templates render view models; they never query the database or call a repository.
- HTMX partial endpoints return the same view model as the full page, not a second logic
  path.

## 7. Bootstrap layer

- `build_container(settings)` wires adapters explicitly; no auto-discovery, no import-time
  side effects, no mutable global registry.
- Settings are immutable and validated at startup; missing required production values fail
  fast.
- The scheduler, dispatcher, and shutdown hooks live here, not in application code.

## 8. Naming and layout

| Kind | Convention | Example |
|---|---|---|
| Aggregate | noun, singular | `LeaveRequest` |
| Value object | noun | `DateRange` |
| Domain event | past tense | `LeaveRequestApproved` |
| Repository port | `<Aggregate>Repository` | `LeaveRequestRepository` |
| Repository adapter | `Sql<Aggregate>Repository` | `SqlLeaveRequestRepository` |
| Use case | verb phrase | `SubmitLeaveRequest` |
| Command / result | `<UseCase>Command` / `<UseCase>Result` | `SubmitLeaveRequestCommand` |
| Port adapter | technology prefix | `DocxTemplateRenderer` |
| Query service | `<Screen>Query` | `TeamCalendarQuery` |

- Domain: `domain/<context>/<aggregate>.py`, `value_objects.py`, `events.py`, `errors.py`.
- Application: `application/<context>/<use_case>.py`; ports in `application/ports/`.
- Infrastructure: `infrastructure/<technology>/...`; table definitions in `db/tables/`.
- No `utils.py`, `helpers.py`, `common.py`, or `base_service.py` dumping grounds. A shared
  function goes to the module that owns the concept.
- Avoid `Manager`, `Processor`, `Handler`, `Helper`, `Impl` suffixes and boolean flag
  parameters. A flag that changes behaviour is two functions or an explicit policy.

## 9. Rejected patterns

| Rejected | Why | Use instead |
|---|---|---|
| Anaemic domain + transaction script in routers | rules become untestable and duplicated | aggregate methods + use case |
| Generic `Repository[T]` / `BaseRepository` with query strings | hides SQL and breaks the dependency rule | per-aggregate port; query service for reads |
| Active Record / ORM entity as domain object | persistence concerns leak into rules | data mapper |
| Service locator / global container | hidden dependencies, untestable | constructor injection |
| Inheritance for reuse (`BaseService`, stateful mixins) | fragile hierarchies | composition |
| CQRS, event sourcing, sagas | out of scope; cost without benefit | transactional outbox |
| `**kwargs` plumbing and untyped dicts across layers | loses the contract | explicit dataclasses/Pydantic at boundaries |
| Catching `Exception` and continuing | hides defects and corrupts state | catch the specific error; let unknown errors fail |
| One transaction per repository call | partial writes | unit of work |
| Lazy loading in templates | queries during rendering, N+1 | query service with explicit selects |
| `datetime.now()` / `date.today()` in business code | untestable date logic | `Clock.now()` |
| String statuses passed around freely | typos and illegal states | enums at the boundary, canonical strings in DB |
| Logging request bodies or PII | privacy violation | log ids and outcomes only |
| Over-abstraction (interface with one impl and no fake, factory for one product) | cost without a witness | concrete class until a second case exists |

## 10. Enforcement

1. `import-linter` contracts in `pyproject.toml` enforce §1 P1. A new contract is added when
   a new layer or context appears.
2. `tests/architecture/test_domain_purity.py` scans `domain/` ASTs for forbidden imports and
   for `datetime.now`, `date.today`, `time.time`, `os.environ`, and network/file modules.
3. A clock grep gate fails the build on wall-clock calls outside `core/clock.py` and the
   adapters that receive an explicit instant.
4. Mapper round-trip tests are required for every persisted aggregate.
5. Coverage gates (domain 90% branch, overall 80%, changed 85%) apply per PR.
6. The reviewer checklist below is part of the PR review; a finding cites the principle or
   section.

## 11. Review checklist

- The dependency rule holds; no outer-layer import in `domain` or `application`.
- Rules are in aggregate methods or the policy engine, not in routers/templates/SQL.
- One use case, one transaction; commit, outbox, event, and audit are atomic.
- Ports are used for every external dependency; adapters are constructed only in bootstrap.
- Error paths are typed and translated; no silent `except Exception`.
- Mapper round-trip and optimistic locking are covered by tests.
- The new code follows the naming table; no dumping-ground module was added.
- No rejected pattern from §9 was introduced.
- The change adds no abstraction without a witness (test fake, second use case, second
  implementation).
