# ADR-0010: Quality gates, CI/CD, reliability, observability, prod harness

- **Status:** Accepted; repository/license assumptions superseded in part by ADR-0017
- **Date:** 2026-12-11
- **Deciders:** project lead

## Context

The project must be testable, reliable, observable, and deliverable from a private repo.
The reviewer may not have LLM keys. GitHub Free/Pro private repositories do not include CodeQL
or secret scanning, and Actions minutes are limited.

## Decision

Adopt a single quality system:

- **Coverage gates:** domain ≥90% branch, overall ≥80%, changed lines ≥85%, all AC covered;
  ratchet; CI blocks merge.
- **Branching:** trunk-based, protected `main`, short-lived branches, squash merge, no direct
  pushes, required checks.
- **CI/CD:** `ci.yml` (lint/type/unit/integration/acceptance/coverage/spec-lint/i18n/security),
  `e2e.yml` (Playwright), `release.yml` (private GHCR + SBOM + Release), `nightly.yml`
  (mutation/audit/e2e). Actions pinned by SHA; minimal permissions; no `pull_request_target`.
- **Security:** gitleaks, bandit, semgrep, trivy, pip-audit, Dependabot; CodeQL only if the
  org has GitHub Code Security. No secrets in CI; LLM keys only local.
- **Reliability:** idempotency keys for all mutations, retries only for transient errors,
  circuit breaker for LLM/external HTTP, timeouts, bulkheads, outbox + DLQ, scheduler
  advisory locks, optimistic locking, graceful degradation.
- **Observability Tier-0:** structured JSON logs, request/trace IDs, `/metrics`, `/healthz`,
  `/readyz`, `/version`, hash-chained audit log; OTel/Grafana Tier-1.
- **Prod harness:** local `compose.prod.yaml` with migrate job, healthchecks, non-root/read-only,
  limits, backup/restore, smoke, runbook; no real staging.
- **Repo/access:** private GitHub, read-only collaborator + fine-grained PAT, `AGENT_RUN.md`,
  release bundle fallback.

## Consequences

- Merge is blocked by quality, not by opinion; coverage and spec lint cannot silently regress.
- CI must stay under ~8 minutes; e2e is separate and path-filtered.
- Private repo constraints are explicit; the plan does not promise unavailable GitHub features.
- Reliability/observability add code and tests; they are part of the Definition of Done.
- The prod harness is local and testable; a real staging environment remains Tier-1.

## Alternatives considered

- **Minimal CI (tests only):** rejected; does not satisfy the requested quality/reliability bar.
- **GitHub Advanced Security:** depends on a paid plan; not assumed.
- **Full OTel/Prometheus/Grafana from day 1:** deferred to Tier-1 to protect the demo deadline.
- **Kubernetes/staging:** rejected for scope; local compose is sufficient for the reviewer.

## References

- `SPEC/08_NFR.yaml`, `SPEC/18_TEST_PLAN.md`, `SPEC/19_DELIVERY_SECURITY.md`,
  `docs/engineering/CI_CD.md`, `docs/engineering/RELIABILITY.md`,
  `docs/engineering/OBSERVABILITY.md`, `docs/engineering/PROD_HARNESS.md`
