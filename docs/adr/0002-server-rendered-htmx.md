# ADR-0002: Server-rendered Jinja2 + HTMX + Tailwind

- **Status:** Accepted
- **Date:** 2026-12-11
- **Deciders:** project lead

## Context

The demo needs a product-looking UI, fast iteration, and testability within 2–3 days.
A SPA adds a second language, build complexity, and client-side state that does not help
the HR workflows. The app must work offline with vendored assets.

## Decision

Use Jinja2 templates, HTMX for partial updates, Tailwind CSS with daisyUI components, and
minimal Alpine.js for small interactions. Vendor HTMX/Alpine locally; build Tailwind CSS at
image-build time; serve static CSS from the app. No CDN at runtime.

## Consequences

- One request/response model; server-side authorization and validation are the only source
  of truth.
- HTMX partials keep pages small; Playwright tests exercise real browser behaviour.
- Tailwind adds a Node build step, but only in the image builder; the runtime image is Python.
- Complex client-side interactions are intentionally limited; if needed later, a small
  component can be added without a full SPA.

## Alternatives considered

- **React/Vue SPA:** rejected for time and duplicated validation/authorization.
- **Bootstrap:** rejected because daisyUI gives a more product-like look faster.
- **Tailwind CDN:** rejected because the offline demo must not depend on outbound calls.

## References

- `SPEC/05_UI.md`, `SPEC/08_NFR.yaml`, `docs/engineering/RULES.md`
