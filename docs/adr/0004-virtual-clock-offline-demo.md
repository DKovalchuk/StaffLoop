# ADR-0004: Virtual clock and offline-first demo

- **Status:** Accepted
- **Date:** 2026-12-11
- **Deciders:** project lead

## Context

The video is limited to 120 seconds, but the product must demonstrate accrual, notice periods,
probation end, and deadlines. Waiting for real time is impossible. The reviewer may not have
LLM keys, and the demo must be reproducible.

## Decision

Introduce a single `Clock` abstraction and a `demo_state.virtual_today` value. All date/time
math uses `Clock.now()` / `Clock.today()`; `datetime.now()` and `date.today()` are forbidden in
application code and tested for. The demo panel can set/tick the clock; ticking runs due jobs
(idempotently). AI mode is optional: `OFFLINE=1` blocks outbound calls at the HTTP client layer
and features degrade to forms/templates with a visible banner.

## Consequences

- Deterministic tests and reproducible demo scenes.
- Jobs must be idempotent and driven by the clock; no hidden wall-clock dependencies.
- Seed data must be time-relative to the virtual date.
- The offline guard becomes a security feature for the reviewer, not just a demo switch.
- Real integrations can be added behind adapters later.

## Alternatives considered

- **Real time:** rejected; impossible to show notice/accrual in the demo window.
- **`freezegun`/monkeypatching:** rejected; hidden global state, poor fit for jobs and browser
  tests.
- **Separate demo build:** rejected; the real app must be the one demonstrated.

## References

- `SPEC/08_NFR.yaml`, `SPEC/17_DEMO_SCRIPT.md`, `SPEC/10_ACCEPTANCE.md` AC-07
