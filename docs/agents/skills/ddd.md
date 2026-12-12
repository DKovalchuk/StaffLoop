# DDD and clean architecture playbook

Normative: [`PATTERNS.md`](../../engineering/PATTERNS.md), [`DDD.md`](../../engineering/DDD.md),
[`SPEC/02_DOMAIN.yaml`](../../../SPEC/02_DOMAIN.yaml).

## Classify the change

| If the change is… | Put it in… |
|---|---|
| an invariant, state transition, calculation | aggregate method or domain service |
| a cross-aggregate business action | application use case |
| a database, HTTP, LLM, DOCX, mail call | adapter behind a port |
| a read for a screen/export | query service returning DTOs |
| an admin configuration action | use case in the `administration` context |

## Aggregate rules

- Identity is a typed id; `version` is optimistic locking.
- Factories (`create`, `submit`, `approve`) validate; no public setters.
- `reconstitute()` loads state without emitting events.
- Events are recorded, not published; `pull_events()` clears them.
- No I/O, no clock, no repository inside the aggregate.

## Use case rules

- One class, one `execute`, one transaction, constructor injection.
- It receives commands/DTOs, not ORM rows or FastAPI models.
- It calls the policy/authorization domain services; it never re-implements a rule.
- It writes state, audit, event/outbox in the same transaction.
- It returns a result DTO; the router maps it to HTTP.

## Ports and adapters

- Repository port per aggregate root: `get`, `add`, `save(expected_version)`.
- No `Repository[T]`, no query strings, no pagination in repositories.
- Adapter name starts with the technology: `Sql…`, `Docx…`, `Oidc…`.
- Mapper is explicit: `to_domain(row)`, `to_row(aggregate)`; add a round-trip test.
- Wire adapters only in `bootstrap`.

## Boundary check

```bash
uv run lint-imports
uv run pytest tests/architecture -q
```

The domain imports the standard library only. Application imports domain and its ports. No
cross-context repository or ORM model. Cross-context integration goes through a port or a
domain event/outbox.

## Common mistakes

- An anaemic aggregate with a service that sets fields.
- A use case that imports SQLAlchemy or builds a response.
- A repository that returns rows/dicts for convenience.
- A domain service that reads a repository or the clock.
- A business rule duplicated in a CHECK constraint, a router, and the aggregate.
- A new generic base class with one implementation and no test fake.
