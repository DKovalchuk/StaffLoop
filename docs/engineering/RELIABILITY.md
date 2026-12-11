# Reliability (StaffLoop)

Status: normative. Reliability is a Tier-0 requirement: the demo must survive a provider
outage, a duplicate click, a double scheduler run, and a retried request without duplicate
side effects or data loss.

## 1. Idempotency

### 1.1 Scope

Every mutating API call, every mutating agent tool, and every internal command that can be
retried accepts an idempotency key. Browser form submissions receive a server-generated key
per rendered form; machine-to-machine calls must supply `Idempotency-Key`. A missing key on
a machine-to-machine mutation is rejected with an RFC 7807 problem response. Agent tools
always require a key for the confirm phase.

### 1.2 Key and request hash

- Header: `Idempotency-Key`, opaque string, 16–128 characters, no semantics.
- Request hash: SHA-256 over the canonical method, path, sorted query string, actor ID, and
  canonical JSON body. The hash never includes the key itself or transport headers.
- Stored record: key, actor ID, request hash, response status, response body, response
  headers subset, created_at, expires_at.
- Storage: `idempotency_keys` table with a unique constraint on `(actor_id, key)`.
- TTL: **24 hours**. After expiry, the same key is a new request. A cleanup job removes
  expired rows; it never removes a record that is still inside the TTL.

### 1.3 Behaviour

| Situation | Behaviour |
|---|---|
| First request | Execute once, store the response, return it |
| Same key, same hash, completed | Return the stored status and body with `Idempotency-Replayed: true`; no side effect |
| Same key, same hash, in flight | 409 `idempotency_in_progress` with `Retry-After`; after the first commit, the retry replays the stored response |
| Same key, different hash | 409 `idempotency_key_reused`; the stored record is not overwritten |
| Same key after TTL | Treat as new; a fresh record is written |
| Server crash after commit, before response | The retry with the same key replays the stored response |

The stored response is the source of truth for replay. The server never re-runs a completed
use case just because the client retried.

### 1.4 Agent tools

- The dry-run phase never mutates and never stores a completed mutation. It returns a
  preview, the decision trace, and a short-lived confirm token.
- The confirm phase requires the key and the token; it re-validates all facts on the server.
- A replayed confirm returns the original result; a reused token with a different payload is
  rejected.
- The audit entry records the tool name, actor, token ID, key, and whether it was a dry run.

### 1.5 Event handlers

- Outbox delivery is at-least-once. Exactly-once is not claimed.
- Every consumer deduplicates on `event_id`; a duplicate delivery is a no-op.
- Consumers also tolerate reordering; when order matters, they compare the aggregate
  version and ignore an event older than the stored state.
- A handler that calls an external system uses an idempotency key derived from `event_id`.

## 2. Retries

Retry only transient failures:

| Retry | Do not retry |
|---|---|
| timeout, connection reset, DNS temporary failure | validation error, 400, 401, 403, 404, 409 business conflict |
| HTTP 429 | non-idempotent call without an idempotency key |
| HTTP 5xx | a domain rule rejection |
| PostgreSQL serialization failure (`40001`), deadlock (`40P01`) | a deterministic application error |

Policy:

- Tool: `tenacity`.
- Maximum attempts: **3** (one initial call plus two retries).
- Backoff: exponential with **full jitter**, base 200 ms, cap 5,000 ms.
- `Retry-After` is honoured for 429 and 503; the wait never exceeds 30 seconds without
  escalation.
- Each retry increments `staffloop_retries_total{operation}` and logs the attempt.
- The request-level retry budget is bounded by the 60-second request timeout; a retry that
  would exceed it is not attempted.
- Internal database transaction retries occur only for serialization/deadlock and only when
  the unit of work has no externally observable side effect before the conflict.

## 3. Circuit breaker

- Targets: the LLM provider and each external HTTP host. The database is not protected by a
  circuit breaker; database failures use timeouts, pool limits, and health checks.
- Failure threshold: **5 consecutive failures** (timeout, connection error, 5xx, 429).
  A 4xx other than 429 is not a breaker failure.
- Cooldown: **30 seconds** in open state.
- Half-open: exactly **one** probe call is allowed. Success closes the circuit; failure
  re-opens it for another 30 seconds.
- Fallback: LLM calls return the offline/degraded result; external calls return their
  documented fallback or a typed error. The flow never hangs on an open circuit.
- Metrics: `staffloop_circuit_state{target}` (0 closed, 1 half-open, 2 open) and
  `staffloop_circuit_failures_total{target}`.
- State is per process. With one demo app instance this is sufficient; a multi-instance
  deployment would need a shared state and is out of scope.
- Tests freeze the clock and assert open, half-open, close, and fallback behaviour.

## 4. Timeouts

| Scope | Value | Enforcement |
|---|---|---|
| HTTP connect | **3 s** | httpx connect timeout |
| HTTP read | **15 s** | httpx read/write/pool timeout |
| LLM call | **60 s** | adapter timeout plus request budget |
| Database statement | **5 s** | `statement_timeout` per session |
| Database lock wait | **3 s** during migrations | `lock_timeout` |
| Incoming request | **60 s** | middleware and server timeout |
| Scheduler job | 120 s | job wrapper |
| Outbox dispatch batch | 30 s | worker loop |

Timeouts are configured, not hardcoded. A timeout is a transient error for retry purposes
only when the operation is idempotent or protected by an idempotency key.

## 5. Bulkheads

| Resource | Limit | Behaviour when exhausted |
|---|---|---|
| LLM concurrency | **4** | queue briefly, then return the offline fallback |
| Database pool | **10** connections, overflow 0 | wait up to the request timeout, then 503 |
| Outbox batch | **50** events | next batch after the poll interval |
| In-process worker | one outbox dispatcher, one scheduler | advisory lock prevents duplication |
| Upload size | configured per document type | reject with a problem response |

Bulkheads prevent one slow provider or one large batch from exhausting the whole app. The
LLM semaphore is released in `finally`; the database connection is returned by the UoW.

## 6. Outbox and dead-letter queue

- The outbox is transactional: the state change and the `outbox_events` row are committed in
  the same transaction. There is no event published before commit.
- Dispatcher: poll every **2 seconds**, claim rows with `FOR UPDATE SKIP LOCKED`, publish,
  mark delivered. Multiple dispatchers are safe.
- Retry: exponential backoff per event, maximum **5 attempts**. The attempt count and the
  last error are stored.
- After 5 failed attempts the event moves to `dead_letter_events` with the payload, error,
  and timestamps. The original request is not rolled back; the failure is visible in
  metrics and the DLQ.
- DLQ replay is an explicit operational action (CLI, T11): it re-publishes one event by ID,
  records the replay in the audit log, and never bypasses consumer idempotency.
- Delivery order is not guaranteed. Consumers handle duplicates and reordering; a consumer
  that cannot tolerate reordering stores and compares `aggregate_version`.
- Metrics: `staffloop_outbox_pending`, `staffloop_outbox_dead_letter_total`,
  `staffloop_outbox_dispatch_seconds`.
- Readiness reports an outbox backlog as degraded when pending exceeds 500 events for more
  than 5 minutes; it does not make the app unready for reads.

## 7. Scheduler

- APScheduler runs in-process; there is no Redis or external queue.
- The scheduler takes a PostgreSQL advisory lock with
  `pg_try_advisory_lock(hashtext('staffloop:scheduler'))` for the duration of a job. A second
  instance that cannot take the lock skips the run.
- Every job is idempotent for its run key (job name plus scheduled date in
  `Europe/Chisinau`). A double run produces one effect.
- Jobs: accrual, reminders, deadline checks, idempotency cleanup, outbox housekeeping. The
  outbox dispatcher is a worker loop, not a scheduled job.
- A job failure is logged with `error_code`, emits a metric, and does not crash the process.
- A missed run is allowed; the next run recalculates from the persisted state. No job depends
  on the previous run having happened.

## 8. Optimistic locking

- Every mutable aggregate table has a `version` integer.
- Updates use an `UPDATE` guarded by `WHERE id = :id AND version = :expected_version`,
  incrementing the version. A zero-row update raises `ConcurrencyConflict`.
- The API maps a conflict to 409 with an RFC 7807 problem response. The client may retry
  with fresh state.
- The application does not silently last-write-wins. A use case may retry once only when it
  has no pre-conflict side effects and the operation is idempotent; otherwise the conflict
  is returned.
- Tests cover two concurrent writers: one succeeds, one conflicts, and no update is lost.

## 9. Graceful degradation

| Failure | Behaviour |
|---|---|
| No LLM key or `OFFLINE=1` | Deterministic forms and offline CV fallback; no outbound call |
| LLM provider down | Retry, open circuit, offline fallback; flows continue |
| External HTTP down | Typed fallback; no hang; flow continues where possible |
| Database down | `/healthz` stays up; `/readyz` returns 503; mutating requests fail with a problem; reads fail fast |
| Outbox backlog | App remains available; readiness reports degraded; DLQ captures poison events |
| Scheduler lock held | Second instance skips; metric records the skip |
| Migration pending | App does not start; the one-shot migrate service must complete first |

The UI shows a degradation notice when AI is offline; the notice is a normal page state, not
an error page. Offline mode never hides the deterministic result behind a spinner.

## 10. Configuration

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | required | PostgreSQL 16 connection string |
| `SECRET_KEY` | required | session signing; no default in production |
| `OFFLINE` | `1` | offline-first default; `0` enables the LLM adapter |
| `LLM_PROVIDER` | `openai-compatible` | provider adapter name |
| `LLM_BASE_URL` | empty | provider endpoint; required when `OFFLINE=0` |
| `LLM_API_KEY` | empty | secret; never committed; required when `OFFLINE=0` |
| `LLM_MODEL` | empty | model identifier |
| `LLM_TIMEOUT_SECONDS` | `60` | LLM call timeout |
| `LLM_MAX_CONCURRENCY` | `4` | semaphore limit |
| `HTTP_CONNECT_TIMEOUT_SECONDS` | `3` | outbound connect timeout |
| `HTTP_READ_TIMEOUT_SECONDS` | `15` | outbound read timeout |
| `DB_POOL_SIZE` | `10` | connection pool size |
| `DB_STATEMENT_TIMEOUT_MS` | `5000` | per-session statement timeout |
| `REQUEST_TIMEOUT_SECONDS` | `60` | incoming request budget |
| `RETRY_MAX_ATTEMPTS` | `3` | total attempts |
| `RETRY_BASE_MS` | `200` | backoff base |
| `RETRY_MAX_MS` | `5000` | backoff cap |
| `CB_FAILURE_THRESHOLD` | `5` | consecutive failures to open |
| `CB_COOLDOWN_SECONDS` | `30` | open-state cooldown |
| `CB_HALF_OPEN_MAX_CALLS` | `1` | probes |
| `IDEMPOTENCY_TTL_HOURS` | `24` | replay window |
| `OUTBOX_BATCH_SIZE` | `50` | claim batch |
| `OUTBOX_POLL_INTERVAL_SECONDS` | `2` | poll interval |
| `OUTBOX_MAX_ATTEMPTS` | `5` | attempts before DLQ |
| `SCHEDULER_ENABLED` | `1` | run scheduled jobs |
| `LOG_LEVEL` | `INFO` | log level |
| `LOG_LLM` | `0` | never logs prompts or completions by default |
| `OTEL_ENABLED` | `0` | Tier-1 tracing, off by default |

Startup validation fails fast on a missing required value, a non-positive timeout, or an
invalid URL. In `OFFLINE=1`, a missing LLM key is valid and logged as `ai_mode=offline`
without the key value.

## 11. Fault-injection tests

The following tests are mandatory before T11 and T13 are considered done:

- transient timeout retried twice, then success;
- transient 500 retried twice, then failure;
- 400 not retried;
- 429 with `Retry-After` honoured;
- retry exhaustion produces a DLQ entry where applicable;
- circuit opens after five failures, one half-open probe, close on success, re-open on
  failure;
- open circuit returns the offline fallback and the flow completes;
- duplicate outbox delivery applies one side effect;
- duplicate event ID is ignored;
- two scheduler instances run one job once;
- optimistic-lock conflict does not lose an update;
- idempotency replay, payload mismatch, concurrent duplicate, and TTL expiry;
- agent-tool dry run does not mutate; confirm with a stale preview is rejected or
  re-evaluated;
- database statement timeout and request timeout are enforced;
- LLM semaphore and outbox batch limits are enforced.

Tests use a frozen clock, `respx`, a fault-injecting adapter, and two database sessions. They
are marked `fault_injection` and run in CI.
