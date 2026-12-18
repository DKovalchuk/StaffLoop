# ADR-0001: Python 3.12 + FastAPI + PostgreSQL 16

- **Status:** Accepted; Python runtime amended by ADR-0019 (2026-12-18)
- **Date:** 2026-12-11
- **Deciders:** project lead

## Context

The author is a C# developer but chose Python as the faster stack for a 2–3 day demo.
The app needs a typed web API, server-rendered UI, background jobs, strong testability,
and a relational model with date/range logic. The team will work with coding agents.

## Decision

Use Python 3.12, FastAPI, synchronous SQLAlchemy 2, Alembic, Pydantic v2, PostgreSQL 16,
and psycopg3. Pin dependencies with `uv.lock`; use `python:3.12-slim` in Docker. Endpoints
are synchronous `def` functions; blocking LLM/HTTP calls run in the threadpool or an adapter
with explicit timeouts.

## Consequences

- One language for domain, API, UI rendering, jobs, tests, and scripts.
- Synchronous SQLAlchemy keeps the demo simple; no async session pitfalls.
- PostgreSQL-specific features (partial indexes, `SKIP LOCKED`, advisory locks, range logic)
  are available.
- Typing via Pydantic/mypy is practical; the domain layer remains framework-free.
- If async throughput ever matters, the adapter boundary allows a later switch.

## Alternatives considered

- **Next.js/TypeScript full-stack:** rejected because the author is faster in Python and the
  team already knows FastAPI patterns.
- **Django:** rejected because the project needs explicit DDD boundaries and a policy engine,
  not a batteries-included CRUD admin.
- **Async SQLAlchemy everywhere:** rejected as unnecessary complexity for the demo.

## References

- `SPEC/01_PRD.yaml`, `SPEC/08_NFR.yaml`, `docs/engineering/DDD.md`
