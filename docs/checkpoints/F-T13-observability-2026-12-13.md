# F-T13 observability checkpoint — 2026-12-13

Scope: `task` (T13 logging slice, production harness verification), depth **L2 (deep)**.
Why L2: `Dockerfile`, auth/agent request context and observability are high-impact areas.
Change: split into two stacked PRs to respect the 400-line cap. PR A (implementation +
integration evidence) is 13 files, 386 changed lines; PR B adds the unit/privacy evidence,
docs and this checkpoint (7 files, 291 changed lines). A third fix PR (8 files, 289 lines)
closes the production-harness findings below.

## 1. Spec and acceptance

- AC: AC-07 (offline demo); no AC scenario is added or changed. T13 stays the owning task.
- `SPEC/` is unchanged by instruction; SPEC_VERSION remains 1.8.6.
- `docs/engineering/OBSERVABILITY.md` §1 is the contract: JSON renderer by default, required
  fields, clock timestamp, startup fields, no PII. `docs/engineering/PROD_HARNESS.md` §4/§12
  and `SPEC/20` correlation rules are honoured. No route, status, canonical name or role
  changed.

## 2. Correctness and edge cases

Red evidence (before implementation):

- `PYTEST_ADDOPTS="-k logging" make test-unit` → `ModuleNotFoundError: staffloop.bootstrap.logging`.
- `PYTEST_ADDOPTS="-k request_logging" make test-integration` → no request log line was
  emitted and the response headers were not captured by the log.

Green evidence:

- `make test-unit` → **1188 passed, 503 deselected**.
- `PYTEST_ADDOPTS="-k request_logging" make test-integration` → **4 passed**.
- Request log: exactly one record per request, `timestamp` from `FixedClock`
  (`2026-06-15T06:00:00Z`), `request_id`/`correlation_id` equal to the response headers,
  `trace_id == request_id`, `actor_id: null` for anonymous, numeric `duration_ms`,
  `error_code: null` on 200.
- 4xx: `/api/v1/me` without a session → 401, `outcome: rejected`, `error_code:
  authentication_required`, level `warning`.
- Startup: `app.startup` carries `version`, `git_sha`, `offline`, `policy_versions`
  (`leave_approval@1`, `leave_approval@2`), `migration_head` (`0007`), `scheduler_enabled:
  false`.
- Privacy: POST with a marker in the body, query string, cookie, Authorization, CSRF header
  and raw offer token → marker absent from stdout; the log records the route template
  `/api/v1/offers/{token}/accept`, not the raw path.
- Real process: `python -m staffloop --port 8009` produced **17/17 valid JSON lines**
  (startup + uvicorn lifecycle + 8 request records), no access-log lines.
- Production image on `127.0.0.1:8010`: `/healthz`, `/readyz`, `/version`, `/metrics`,
  `/auth/login` → 200; Docker logs are JSON with `environment: prod_harness`.

## 3. Tests

- Unit: `tests/unit/test_logging.py` (JSON fields, clock timestamp, pretty opt-in,
  idempotent reconfiguration, settings defaults/env, startup without a database).
- Integration: `tests/integration/test_request_logging.py` (request fields, 4xx error code,
  privacy, startup with the real migration head).
- Audit chain: `test_chain_verifies` and `test_0004_keeps_a_pre_t03_audit_chain_verifiable`
  pass (`1 passed` each).
- Coverage: not run for this checkpoint; the PR runs `make coverage`.

## 4. Security and privacy

- `route_template()` prevents raw path/offer-token leakage; `errors.py` uses it for unhandled
  errors. Query strings, bodies, cookies, Authorization and CSRF are never logged.
- `actor_id` is a UUID only (user id for sessions, agent-token id for agents).
- No secret/DSN is logged; startup asserts `postgresql+psycopg` is absent.
- No new dependency; no telemetry or log shipper.

## 5. Data and migrations

n/a — no schema or migration change. Startup reads `alembic_version` read-only and degrades
to `unknown` when the database is unavailable.

## 6. Architecture and code quality

- `bootstrap/logging.py` is composition-root wiring; `tracing.route_template` is the single
  HTTP route helper used by both request logging and unhandled-error logging.
- `make lint`, `make type`, `make test-quality`, `make spec`, `make i18n` pass.
- `_enable_staffloop_loggers` re-enables app loggers after Alembic `fileConfig` in the
  per-test migration fixture; the cleaner `disable_existing_loggers=False` lives in
  `migrations/` and is out of this task's allowed files.

## 7. Reliability and operations

- `/healthz`, `/readyz`, `/version`, `/metrics` return 200 in the production image.
- `docker compose -f compose.prod.yaml --env-file .env.prod config` → exit 0 (read-only
  rootfs, cap drop, logging rotation present).
- `make prod-up` could not bind port 8000 (held by a parallel task in the shared host); the
  harness was started through a temporary port override on 8010 for the smoke, then stopped
  with `make prod-down`. The fix PR binds prod/staging to `127.0.0.1` only.
- `make demo-seed` (new target) seeded the composed database (14 users, 6 roles, 79 role
  permissions); `pytest -m prod_smoke` with `BASE_URL=http://127.0.0.1:8010` → **5 passed**.
- `make prod-backup` → dump + documents archive with SHA-256; `make prod-restore FILE=...` →
  checksum and tar OK, `pg_restore` into `staffloop_restore_check`, audit chain
  `ok=True checked=1`, check database dropped.
- Rollback: revert this commit; the runtime falls back to uvicorn's default handler, and the
  Dockerfile/Makefile entrypoint is restored. No persistent state or migration to undo.

## 8. Findings

| Severity | Finding | Disposition |
|---|---|---|
| resolved | The coherent slice is ~660 changed lines, over the 400-line cap. | Split per the brief: PR A (implementation + request/startup/4xx integration, 386 lines) and stacked PR B (unit/privacy tests, docs, checkpoint). |
| resolved | `docs/runbook.md` was absent while `PROD_HARNESS.md` §10/§12 and T13 DoD name it. | Added `docs/runbook.md` in the harness fix PR. |
| resolved | `pytest -m prod_smoke` had no tests, so `make prod-smoke` could not pass. | Added `tests/prod_smoke/test_prod_smoke.py`; 5 read-only checks passed against the composed stack; `make demo-seed` added to match the documented seed step. |
| resolved | `restore.sh` verified checksum and `pg_restore` but not the audit chain/documents pair. | The script now verifies the documents archive, restores the dump, runs `SqlAuditLog.verify()` (`ok=True checked=1`) and drops the check database; the docs match the script. |
| resolved | `compose.prod.yaml`/`compose.staging.yaml` published `0.0.0.0`, while the docs say loopback. | Both bind `127.0.0.1`; `docker compose config` shows `host_ip: 127.0.0.1`. |
| decision | `scheduler_enabled: false` is logged because Tier-0 has no in-process scheduler; `RELIABILITY.md` §7/§10 describe one. | Truthful field; the runbook lists the missing scheduler under known limitations; scheduler remains a separate gap. |
