# Production harness (local)

Status: normative for the Tier-0 delivery. StaffLoop is delivered as a local
production-like Docker Compose stack. Production is local; staging is the same contract on
port 8001 (`compose.staging.yaml`) and can run locally or on a future self-hosted runner.

## 1. Goals and non-goals

Goals:

- one command starts the database, runs migrations once, and starts the app;
- the app runs as a non-root user with a read-only root filesystem and no host mounts;
- health checks, restart policy, resource limits, and log rotation are configured;
- backup and restore are scripted and verified;
- a smoke test proves the released image serves the seeded demo;
- a reviewer can run the same stack locally without cloud services or LLM keys.

Non-goals: multi-host orchestration, Kubernetes, TLS termination, horizontal scaling,
managed Postgres, real SSO, and a public URL.

## 2. Services

`compose.prod.yaml` defines exactly three services:

| Service | Image | Purpose | Restart |
|---|---|---|---|
| `db` | `postgres:16` pinned by digest | PostgreSQL 16 data store | `unless-stopped` |
| `migrate` | the StaffLoop image pinned by digest | one-shot `alembic upgrade head` | `no` |
| `app` | the StaffLoop image pinned by digest | FastAPI + Jinja/HTMX application | `unless-stopped` |

- `migrate` depends on `db` with `condition: service_healthy`.
- `app` depends on `db` with `condition: service_healthy` and on `migrate` with
  `condition: service_completed_successfully`.
- The app image is the same tested image built once by CI on `main`; the compose file
  references `${IMAGE:-staffloop:prod}` (digest in a remote environment, local tag for the
  harness). `release.yml` only retags the tested digest.
- `app` publishes only `127.0.0.1:8000:8000`. `db` publishes no port. The compose network is
  internal; only the app port is bound to loopback.
- Named volumes: `db_data` for PostgreSQL, `documents_data` for generated documents. No host
  bind mounts, no `docker.sock`, no host network.
- The stack requires Docker Compose v2 (the `service_completed_successfully` condition).

### 2.1 Staging

`compose.staging.yaml` mirrors the production contract on `127.0.0.1:8001`, with its own
`.env.staging`, database and volumes. `make staging-up` builds `staffloop:staging` and starts
it; `make staging-smoke` checks `/healthz`, `/readyz`, `/version`. The remote path uses the
same file with `IMAGE=ghcr.io/...@sha256:...` and a migrate job, gated by `CD_ENABLED`.

## 3. Security baseline

| Control | Setting |
|---|---|
| User | app and `migrate` run as UID/GID `10001:10001`; the image creates the user |
| Root filesystem | `read_only: true` for app and `migrate`; the database image uses a writable data volume and documented tmpfs where its official image requires it |
| Writable paths | `tmpfs: /tmp:size=64m,mode=1777`; `documents_data` mounted writable |
| Capabilities | `cap_drop: [ALL]`; add none |
| Privilege escalation | `security_opt: ["no-new-privileges:true"]` |
| PIDs limit | app 256, db 512, migrate 128 |
| Stop grace | at least 30 seconds for app and db |
| Init | `init: true` for the app where PID 1 reaping is needed |
| Host mounts | none |
| Docker socket | not mounted |
| Network | internal `backend` network with `internal: true`; app port bound to `127.0.0.1` only |
| Environment | `.env.prod` (gitignored, mode `600`); `.env.prod.example` documents names only |
| Secrets | `SECRET_KEY` and database password generated locally; never committed |
| Telemetry | none; `OTEL_ENABLED=0`; no external log shipper |
| LLM keys | absent by default; `OFFLINE=1` makes them unnecessary |

The image is built in two stages: build dependencies are not present in the runtime layer.
The base image is pinned by digest. `PYTHONDONTWRITEBYTECODE=1` prevents writes to a
read-only filesystem. Alembic runs in the one-shot `migrate` container with a writable
`/tmp` only.

`SECRET_KEY` generation:

```bash
openssl rand -hex 32
```

The value goes into `.env.prod`, which is ignored by git. It is never printed in logs, health
payloads, or the release notes.

## 4. Resource limits and logs

| Service | CPU | Memory | Notes |
|---|---|---|---|
| `db` | 2.0 | 1 GB | `shared_buffers` left at the Postgres default for the demo |
| `migrate` | 0.5 | 512 MB | one-shot |
| `app` | 1.0 | 1 GB | one uvicorn worker; the scheduler and outbox run in-process |

Compose v2 `cpus` and `mem_limit` are used; no swarm-only `deploy` block is required. Limits
are a guard against a runaway process, not a benchmark.

Logging for every service:

```yaml
logging:
  driver: json-file
  options:
    max-size: "10m"
    max-file: "3"
```

No log driver ships logs off the host. The app logs JSON to stdout; Docker rotates it.

## 5. Environment

`.env.prod.example` contains names and safe defaults, never secrets:

```dotenv
APP_ENV=prod_harness
SECRET_KEY=replace-with-a-long-random-secret
DATABASE_URL=postgresql+psycopg://staffloop:staffloop@db:5432/staffloop
DEMO_MODE=0
OFFLINE=1
LOG_LEVEL=INFO
LOG_FORMAT=json
BUSINESS_TIMEZONE=Europe/Chisinau
POSTGRES_USER=staffloop
POSTGRES_PASSWORD=change-me
POSTGRES_DB=staffloop
```

- `OFFLINE=1` is the default. The demo must not need an LLM key.
- `DEMO_MODE=0` is the production-harness default: the demo login list, demo panel and
  `/demo/*` endpoints are local-demo features and must not be enabled on a shared harness.
- To enable AI mode, set `OFFLINE=0`, `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_MODEL`, and
  `LLM_API_KEY` in `.env.prod` (never in git).
- `DATABASE_URL` is constructed by compose from the `POSTGRES_*` values and passed to both
  `migrate` and `app`.
- `.env.prod` is gitignored and `chmod 600`; `.env.prod.example` is committed.

## 6. Migrations

- The `migrate` service runs `alembic upgrade head` and exits 0.
- `app` does not start until `migrate` exits successfully. A failed migration leaves the app
  stopped and the error in the `migrate` logs.
- Only one `migrate` container runs. The compose file does not restart it.
- Before an upgrade on an existing database, take a backup (section 8). The migration is
  forward-only after merge; a defect is corrected by a new revision.
- The migration runs with a `lock_timeout` of 3 seconds for DDL to avoid blocking the app
  indefinitely.
- The app verifies the database revision at startup and refuses to start on a mismatch; the
  readiness check reports the mismatch.
- The demo seed is explicit, not automatic in `prod-up`: `make demo-seed` loads
  `SPEC/06_SEED.yaml` into a migrated database. A fresh database has schema but no demo
  users until the seed runs. `POST /demo/reset` resets the seeded state in the running app.

Commands:

```bash
make prod-migrate
make demo-seed
docker compose -f compose.prod.yaml run --rm migrate
```

## 7. Make targets

| Target | Behaviour |
|---|---|
| `make prod-up` | validate `.env.prod`; build the local `staffloop:prod` image; `docker compose up -d`; wait for `/readyz`; print the local URL |
| `make prod-down` | `docker compose down`; preserve named volumes; do not delete data |
| `make prod-migrate` | run the one-shot `migrate` service and show its exit status |
| `make demo-seed` | load `SPEC/06_SEED.yaml` into the migrated database; explicit, not automatic |
| `make prod-smoke` | require the demo seed, then call health/version/metrics and run `pytest -m prod_smoke` against `BASE_URL` |
| `make prod-backup` | `pg_dump` custom format plus a `documents_data` archive, both UTC-timestamped under `./backups/`; write SHA-256 files |
| `make prod-restore` | verify a dump and the matching documents archive, restore into a throwaway database, verify the audit chain, then drop the check database; a live restore is manual (runbook §5) |

`make prod-up` fails if `.env.prod` is missing, if `SECRET_KEY` is empty, or if
the app does not become ready within 60 seconds. `make prod-down` never passes `-v`; deleting
volumes is a separate, explicit operator action.

## 8. Backup and restore

### 8.1 Backup

```bash
mkdir -p backups
docker compose -f compose.prod.yaml exec -T db \
  pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc \
  > "backups/staffloop_$(date -u +%Y%m%dT%H%M%SZ).dump"
sha256sum "backups/staffloop_20261211T180000Z.dump" > "backups/staffloop_20261211T180000Z.dump.sha256"
```

- Custom format (`-Fc`) so `pg_restore` can select objects.
- The dump is written on the host through the shell redirection, not through a host mount.
- The checksum file is mandatory; `prod-restore` refuses a dump without a matching checksum.
- A backup is taken before every migration on an existing database and before a release
  upgrade.
- Generated documents live in the `documents_data` volume and are immutable after
  generation. `make prod-backup` also archives that volume to
  `backups/documents_<UTC>.tar.gz` with a matching SHA-256 file. The database dump and the
  document archive are a consistent pair: `prod-restore` verifies both checksums and the tar
  integrity, and a live restore must restore the archive together with the database.

### 8.2 Restore verification

`make prod-restore FILE=backups/staffloop_20261211T180000Z.dump`:

1. Verify the dump exists and its SHA-256 matches.
2. Verify the matching `documents_<stamp>.tar.gz` archive checksum and tar integrity when the
   archive is present.
3. Create `staffloop_restore_check` in the running `db` container.
4. `pg_restore --no-owner --no-privileges` into the check database.
5. Verify the append-only audit hash chain with the application adapter
   (`SqlAuditLog.verify()`); a broken chain is a failure, not a warning.
6. Drop the check database and report success.

The script never touches the live database. A live restore is an explicit operator procedure:
stop the app, restore the dump into the live database, restore the documents archive into
`documents_data`, start the app, and run `make prod-smoke` (see `docs/runbook.md` §5). Keep
the pre-restore dump until the smoke passes. The restore test is performed at least once
against the release image and recorded in the release checklist.

## 9. Smoke test

`make prod-smoke` runs after `prod-up`, `make demo-seed`, and against the released digest.

HTTP checks:

```bash
curl -fsS "http://127.0.0.1:8000/healthz"
curl -fsS "http://127.0.0.1:8000/readyz"
curl -fsS "http://127.0.0.1:8000/version"
curl -fsS -o /dev/null -w '%{http_code}' "http://127.0.0.1:8000/metrics"
curl -fsS -o /dev/null -w '%{http_code}' "http://127.0.0.1:8000/auth/login"
```

`pytest -m prod_smoke` with `BASE_URL=http://127.0.0.1:8000` covers:

- health, readiness, version and metrics return 200;
- the login page renders as HTML;
- `/version` reports the offline/AI mode and contains no secret;
- the demo reset endpoint is not called; smoke is read-mostly and does not corrupt the seed.

`prod_smoke` tests do not use LLM keys, do not send e-mail, and do not require network access.
Seeded demo login, balance and request-flow checks remain a Tier-1 smoke extension.

## 10. Runbook outline

`docs/runbook.md` (T13) expands this outline:

- start, stop, restart, and inspect logs;
- health and readiness triage;
- migration failure and pending-revision recovery;
- backup, restore verification, and live restore;
- rotate `SECRET_KEY` (sessions invalidated) and the database password;
- outbox backlog and DLQ replay;
- scheduler lock held by a dead instance;
- disk full and log rotation;
- missing demo seed (login returns no demo user) and a busy port 8000;
- image update to a new digest and rollback to the previous digest;
- demo reset and clock reset;
- known limitations: single instance, no TLS, no external telemetry.

## 11. Release and rollback

- The release image is built once and referenced by digest in `compose.prod.yaml`.
- A reviewer pulls the private image with a `read:packages` PAT and runs the same compose
  file.
- Rollback: change the digest back to the previous release, run `make prod-up`, verify
  `/version` and smoke. If the database changed, restore the pre-release backup.
- Never rebuild an image from a branch for a rollback.

## 12. Acceptance

The harness is accepted when:

- `docker compose -f compose.prod.yaml config` validates without warnings;
- `make prod-up` reaches ready in under 60 seconds on a warm image;
- `make prod-smoke` passes;
- the app runs as non-root, with read-only rootfs, dropped capabilities, and no host mounts;
- `make prod-backup` and `make prod-restore` verify a dump and the audit chain;
- the documented rollback to the previous digest works;
- no secret, `.env.prod`, LLM key, or telemetry endpoint is present in the repository or the
  image;
- `/version` reports product, spec, API and schema versions plus the build identity
  (commit and build time); the released digest is in the GitHub Release;
- T13 records the runbook and the verified restore result.
