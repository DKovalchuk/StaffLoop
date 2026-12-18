# Observability (StaffLoop)

Status: normative Tier-0. The goal is to explain what happened in a demo run without a
production observability stack: JSON logs, request correlation, a Prometheus endpoint,
health checks, and a tamper-evident audit log. External telemetry is off by default.

## 1. Logging

- Library: `structlog` with the JSON renderer in every environment except an explicit local
  pretty mode. `LOG_FORMAT=json` is the default; `LOG_FORMAT=pretty` is opt-in for a
  developer machine and is never set in CI, staging or the production harness. `GIT_SHA`
  supplies the build identity shown by the startup log and never contains a secret.
- One JSON object per line on stdout. No multi-line stack traces in the message; exceptions
  are rendered as fields.
- Required fields on every log record:

| Field | Type | Meaning |
|---|---|---|
| `timestamp` | ISO 8601 UTC | event time from `Clock.now()` |
| `level` | string | `debug`, `info`, `warning`, `error`, `critical` |
| `version` | string | application version |
| `request_id` | string | request correlation, from `X-Request-ID` or generated |
| `correlation_id` | string | business-operation UUID, from `X-Correlation-ID` or derived |
| `trace_id` | string | logical trace; equals `request_id` unless a trace spans jobs |
| `actor_id` | string or null | user or agent-token principal UUID, never a name |
| `action` | string | stable verb, for example `leave.submit` |
| `outcome` | string | `success`, `rejected`, `failed`, `degraded` |
| `duration_ms` | number | elapsed milliseconds |
| `error_code` | string or null | stable code for failures |

Optional fields: `event`, `service`, `environment`, `route`, `method`, `status_code`,
`policy_version`, `absence_type`, `document_id`, `job`, `attempt`, `circuit_state`.

- Stable action names, not free text. `action` is part of the log contract; renaming it is a
  breaking observability change and is noted in the changelog.
- Log levels:
  - `debug` for development detail, off in CI and production by default;
  - `info` for accepted requests, decisions, job runs, startup/shutdown;
  - `warning` for retries, degradation, circuit half-open, outbox backlog;
  - `error` for failed operations with a typed error;
  - `critical` only for inability to serve (database unavailable at startup, migration
    mismatch).
- Error logs include `error_code`, exception class, and a safe message. They never include
  stack traces in the client response; the stack trace is a log field in non-production
  debugging only.
- A request log is emitted once per request in middleware, with `duration_ms` and status.
  Long operations emit their own domain logs with the same `request_id`.
- Startup logs: version, git SHA, offline mode, policy versions loaded, migration head,
  scheduler enabled. No secret values, no connection strings with passwords.
- Log rotation is handled by Docker (`json-file`, max 10 MB, 3 files). The app does not write
  its own log files.

Example:

```json
{"timestamp":"2026-12-11T18:04:11.482Z","level":"info","version":"0.2.0","request_id":"0f0f6f5e-6a8e-4a5b-9c2e-0f8a2e0d1c11","trace_id":"0f0f6f5e-6a8e-4a5b-9c2e-0f8a2e0d1c11","actor_id":"7c7d4d2e-0d0f-4d1a-9a3e-1f0f0e2b7a44","action":"leave.submit","outcome":"success","duration_ms":41,"error_code":null,"policy_version":"leave_approval@1"}
```

### 1.1 Request correlation

- Middleware echoes a valid `X-Request-ID` (`^[A-Za-z0-9._:-]{8,128}$`) or generates one.
- `X-Correlation-ID` is an RFC 4122 UUID: echoed when supplied, derived from the request id
  when absent, and `400 validation_failed` (pointer `X-Correlation-ID`) when malformed.
  Every response carries both headers; both are bound to the request state and structlog
  context.
- `trace_id` is a separate logical trace; for a normal request it equals `request_id`. For a
  scheduled job or an outbox consumer it is generated and stored on the event/audit record.
- Outgoing LLM/HTTP calls propagate the trace ID where the protocol allows it.
- Audit entries and outbox events store the trace ID so a decision can be followed from the
  HTTP request to the generated document.

### 1.2 Privacy rules

- Never log request bodies, response bodies, query strings, cookies, authorization headers,
  API keys, session IDs, CSRF tokens, CV text, medical details, document content, names,
  e-mails, phone numbers, addresses, or ID numbers.
- `actor_id` is a UUID. If a join to a person is needed, use the audit trail, not logs.
- IP addresses and user agents are not logged by default. A local debugging profile may log a
  truncated user agent only when the operator opts in.
- `LOG_LLM=0` is the default. It disables prompt and completion logging entirely. If an
  operator enables LLM logging for local debugging, prompts and completions are not written
  to the structured log; only token counts, latency, model, and a content hash are recorded.
  This exception is documented in the README and never enabled in CI or the release compose.
- Logs are local stdout. No log shipper, no SaaS, no analytics in the browser.

## 2. Metrics

Endpoint: `GET /metrics`, Prometheus text exposition. The app listens on loopback in the
production harness; the endpoint is not linked from the UI and carries no PII.

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `staffloop_http_requests_total` | counter | `method`, `route`, `status` | request count; `route` is the template, not the raw path |
| `staffloop_http_request_duration_seconds` | histogram | `method`, `route` | latency |
| `staffloop_decisions_total` | counter | `outcome`, `absence_type`, `policy_version` | policy decisions |
| `staffloop_llm_calls_total` | counter | `provider`, `operation`, `outcome` | LLM calls |
| `staffloop_llm_errors_total` | counter | `error_code` | LLM errors |
| `staffloop_retries_total` | counter | `operation` | retry attempts |
| `staffloop_circuit_state` | gauge | `target` | 0 closed, 1 half-open, 2 open |
| `staffloop_circuit_failures_total` | counter | `target` | consecutive failure transitions |
| `staffloop_outbox_pending` | gauge | none | undispatched events |
| `staffloop_outbox_dead_letter_total` | counter | none | events in DLQ |
| `staffloop_outbox_dispatch_seconds` | histogram | none | dispatch latency |
| `staffloop_job_runs_total` | counter | `job`, `outcome` | scheduled job runs |
| `staffloop_job_duration_seconds` | histogram | `job` | job latency |
| `staffloop_idempotency_replays_total` | counter | none | replayed requests |
| `staffloop_agent_tool_calls_total` | counter | `tool`, `outcome` | agent tool usage |
| `staffloop_db_pool_in_use` | gauge | none | checked-out connections |
| `staffloop_build_info` | gauge | `version`, `git_sha` | always 1 |

The NFR lists logical series names. The exposition maps them with the `staffloop_` prefix:
`http_requests_total` becomes `staffloop_http_requests_total`,
`decisions_total_by_outcome` becomes `staffloop_decisions_total{outcome}`,
`llm_calls_total_by_status` becomes `staffloop_llm_calls_total{outcome}`,
`outbox_events_pending` becomes `staffloop_outbox_pending`, and `jobs_runs_total` becomes
`staffloop_job_runs_total{job,outcome}`.

Cardinality rules:

- `route` is the FastAPI route template (`/api/v1/requests/{id}`), never the raw URL.
- `actor_id`, `request_id`, `document_id`, and free text are never metric labels.
- `policy_version`, `absence_type`, `outcome`, `tool`, and `status` are bounded enums.
- A new label requires a review for cardinality and privacy.
- No exemplars containing user data.

A scrape interval of 15 seconds is sufficient. Tier-0 does not ship Prometheus or Grafana;
the endpoint exists for local inspection and for the Tier-1 observability profile. The
`/metrics` response is not cached.

## 3. Health checks

### 3.1 `GET /healthz` (liveness)

- Returns 200 when the process is running and can serve HTTP.
- Does not check the database, migrations, LLM, or outbox. A dependency outage must not
  restart a healthy process.
- Body: `{"status":"ok","version":"0.2.0"}`.
- Docker healthcheck for the app uses `/healthz`; compose `depends_on` uses readiness.

### 3.2 `GET /readyz` (readiness)

Checks:

| Component | Failure | Effect |
|---|---|---|
| Database connectivity | cannot connect or query | 503 |
| Migration state | database revision is behind the code head | 503 |
| Outbox | pending > 500 for more than 5 minutes | 200 with `degraded` |
| Scheduler lock | lock held by another instance | 200 with `degraded` |
| AI mode | `OFFLINE=1` or circuit open | 200 with `ai: offline`; never a failure |

- 200 when all blocking checks pass; 503 when a blocking check fails.
- Body includes `status` (`ok`, `degraded`, `failing`), `version`, and a `checks` object with
  one entry per component.
- The response contains no secrets, connection strings, host names, or stack traces.
- The compose app healthcheck calls `/healthz` with a 5-second timeout, 10-second interval, 5
  retries, and a 30-second start period. `make prod-up` additionally waits for `/readyz` so a
  database or migration failure is visible before smoke tests run.

### 3.3 `GET /version`

Returns the canonical `VersionResponse`: product name/version, spec/API/schema versions,
git SHA, build time, environment, and the offline/AI state. See
[`VERSIONING.md`](VERSIONING.md). It is safe for anonymous callers and contains no secrets.

### 3.4 Operational endpoints

`/healthz`, `/readyz`, `/version`, and `/metrics` are unversioned, unauthenticated, and bound
to the internal network in the production harness. They are not part of `/api/v1`.

## 4. Audit trail

The audit log is separate from application logs and is not mutable through the application.

- Append-only table `audit_logs`; no update or delete path in the app.
- Hash chain: each entry stores `prev_hash` and `entry_hash`; `entry_hash` is SHA-256 over
  the canonical entry (including `prev_hash`). The first entry uses a genesis value of 64
  zeroes.
- Required semantics: entry ID/sequence, timestamp from `Clock.now()`, actor ID, action,
  object type and ID, outcome, trace ID, and a payload hash. Before/after snapshots are stored
  only when they contain no PII, medical, or document content; otherwise a hash/reference is
  stored.
- Every decision, approval, delegation, document generation, access revocation, policy
  change, demo reset, and agent-tool confirm writes an audit entry.
- Medical details, CV content, and document content are not stored in the audit payload;
  store an object reference and a hash.
- Verification: `GET /admin/audit/verify` is restricted to `owner` (and the demo admin
  surface). It walks the chain and returns `valid`, the number of checked entries, and the
  first broken entry if any.
- A broken chain is a critical finding: the verification response says so, the log entry is
  `error`, and the run is not presented as compliant.
- Audit retention: for the demo, the seeded database keeps the full chain. No automatic
  deletion. A production deployment would define retention and archival; that is Tier-1.
- Database permissions: the application role can append and select; it cannot update or
  delete audit rows. The migration grants the minimum privileges.

## 5. Tracing (Tier-1)

- OpenTelemetry is **off by default**: `OTEL_ENABLED=0`.
- When enabled, the app exports OTLP/HTTP traces to an explicitly configured endpoint. There
  is no default collector and no external SaaS endpoint.
- Instrumentation: FastAPI requests, SQLAlchemy statements, httpx client calls, and the LLM
  adapter. Scheduled jobs and outbox consumers create their own spans.
- No PII in span attributes. Prompts, completions, CV text, and document content are never
  span attributes; use content hashes and lengths.
- Sampling: parent-based, 100% locally; a production sampler is out of scope.
- Disabling tracing must not change any functional behaviour. The app starts and serves with
  no OTel packages configured.
- Tier-0 does not depend on a collector, Grafana, or any external telemetry.

## 6. Alerting and dashboards

- Tier-0 has no external alerting. The demo relies on health checks, structured logs, and
  the `/metrics` endpoint.
- The production harness healthcheck restarts the app only for liveness failures; readiness
  failures are surfaced in `docker compose ps` and the logs.
- Tier-1 adds a Prometheus/Grafana profile with dashboards for request rate, latency,
  decisions, LLM errors, retries, circuit state, outbox backlog, and job runs. It is a
  separate compose profile and never required for the demo.

## 7. Observability review checklist

- Every new endpoint has an `action` name, a request log, and a metric label bounded by an
  enum.
- Every new background job emits `staffloop_job_runs_total` and a duration histogram.
- Every new external call is covered by the circuit/retry metrics.
- Every new decision writes a `DecisionTrace` and increments `staffloop_decisions_total`.
- No new log field contains PII; `LOG_LLM` remains 0.
- Health checks remain dependency-accurate: liveness does not fail on a DB outage.
- `/version` and `/healthz` report the deployed version.
- The audit chain covers the new mutation and passes verification.
- No telemetry endpoint, CDN, font, or analytics script is added to the UI.
