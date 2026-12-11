# ADR-0008: DDD-lite modular monolith

- **Status:** Accepted
- **Date:** 2026-12-11
- **Deciders:** project lead

## Context

The team wants DDD for testability and a clear domain model. The delivery window is 2–3 days.
Full tactical DDD with CQRS and event sourcing would consume the time needed for the demo and
the three core flows.

## Decision

Use a modular monolith with bounded contexts: Identity & Access, People & Contracts, Absences,
Hiring, Offboarding, Documents/Notifications. Layers: `domain` (pure Python), `application`
(use cases, ports), `infrastructure` (SQLAlchemy, LLM, DOCX, outbox), `interfaces` (FastAPI,
Jinja/HTMX, CLI), `bootstrap` (settings, DI). Model aggregates with invariants (Employee,
LeaveRequest, LeaveBalance, Candidate/Offer, OffboardingCase, ApprovalPolicy), value objects,
domain events, repository per aggregate, Unit of Work, and outbox in the same transaction.
No CQRS, event sourcing, microservices, or generic repository. Core aggregates use domain
dataclasses plus explicit persistence mappers; reference data may use ORM directly.

## Consequences

- Domain tests run without a database; application tests use fakes; integration tests use
  real Postgres.
- Cross-context coupling is limited to application services and domain events.
- Mapping code is a deliberate cost for core aggregates; reference data stays simple.
- The architecture is demo-complete but can grow into a product without a rewrite.

## Alternatives considered

- **Full tactical DDD + CQRS + ES:** rejected for deadline and complexity.
- **CRUD/anemic model:** rejected; the policy/approval logic needs invariants and tests.
- **Microservices:** rejected; operational overhead with no demo value.

## References

- `docs/engineering/DDD.md`, `SPEC/02_DOMAIN.yaml`, `SPEC/00_INDEX.md`
