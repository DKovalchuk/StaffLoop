# StaffLoop operator runbook (local production harness)

Status: operational runbook for the Tier-0 local production-like stack. It documents the
commands and the recovery path; it is not a hosted-service runbook. The harness contract is
in [`docs/engineering/PROD_HARNESS.md`](engineering/PROD_HARNESS.md), the smoke sequence in
[`SPEC/19_DELIVERY_SECURITY.md`](../SPEC/19_DELIVERY_SECURITY.md) §11, and the release
checks in `docs/engineering/CI_CD.md`.

## 1. Start, stop, ports

```bash
cp .env.prod.example .env.prod          # once; fill SECRET_KEY and POSTGRES_PASSWORD
make prod-up                            # db + migrate + app; waits for /readyz
make prod-down                          # stop and remove the containers (volumes stay)
docker compose -f compose.prod.yaml --env-file .env.prod logs -f app
docker compose -f compose.prod.yaml --env-file .env.prod ps
```

- Only the app is published, on loopback `127.0.0.1:8000`. The database has no host port.
- `make prod-up` fails if port 8000 is taken; stop the conflicting process or the other
  compose project first (`ss -ltn 'sport = :8000'`).
- `.env.prod` is gitignored and must stay `chmod 600`; never pass secrets on the command line.

## 2. Health, readiness, version

```bash
curl -fsS http://127.0.0.1:8000/healthz      # process is up
curl -fsS http://127.0.0.1:8000/readyz       # DB and migrations are ready
curl -fsS http://127.0.0.1:8000/version      # version, offline/AI mode, no secrets
make prod-smoke                              # health/ready/version/metrics/login smoke
```

- `/healthz` 200 means the process serves HTTP; it does not prove the database.
- `/readyz` 503 means the database cannot answer a query; check `logs db` and the
  `POSTGRES_*` values in `.env.prod`.
- `/readyz` 200 with a degraded check is still a serving app; report the degraded component.
- `/version` and `/metrics` are unauthenticated but loopback/internal only.

## 3. Migrations

```bash
make prod-migrate                        # one-shot alembic upgrade head
docker compose -f compose.prod.yaml --env-file .env.prod logs migrate
```

- `app` starts only after `migrate` exits 0. A failed migration leaves the app stopped; read
  the migrate log, fix the cause, take a backup, and re-run.
- Migrations are forward-only after merge; a defect is corrected by a new revision. Never
  edit a merged migration.
- Pending revision on `/readyz`: run `make prod-migrate`, then `make prod-up` again.

## 4. Seed, demo reset and clock

```bash
make seed                                # demo personas, policies, reference data, documents
make demo-reset                          # reset the demo data through the app path
```

- The demo clock is controlled from the demo panel or `POST /demo/clock`; business time is
  independent from the session lifetime.
- A fresh harness without a seed has no demo personas. Run `make seed` once.
- `DEMO_MODE=0` disables `/demo/*` and the role switcher; the demo panel then 404s.

## 5. Backup and restore

```bash
make prod-backup                         # backups/staffloop_<utc>.dump + documents archive + SHA-256
make prod-restore FILE=backups/staffloop_<utc>.dump
```

- The backup is a `pg_dump -Fc` plus a `documents_data` archive, both with `.sha256` files.
- `make prod-restore` verifies the checksum, restores into `staffloop_restore_check`, verifies
  the append-only audit hash chain with the application adapter, and drops the check database.
  The live database is not touched.
- A live restore is a manual operation: stop the app, restore into the database, start the
  app, and re-run `make prod-smoke`. Keep the pre-restore dump until the smoke passes.
- The documents archive must be restored into the `documents_data` volume; the database alone
  is not a complete backup.

## 6. Secret rotation

- `SECRET_KEY`: generate a new value (`openssl rand -hex 32`), update `.env.prod`, restart
  the app. All sessions and agent tokens become invalid; re-login is expected.
- Database password: `ALTER USER staffloop WITH PASSWORD '...'` in the database, update
  `POSTGRES_PASSWORD` in `.env.prod`, then restart `db` and `app`. Take a backup first.
- Reviewer/CI tokens live outside the repository; revoke the old PAT after rotating it.
- Never rotate a secret by editing a committed file or by passing it as a Docker build arg.

## 7. Rollback

1. Change `IMAGE` to the previous release digest (or the previous local tag for the harness).
2. Run `make prod-up`; verify `/version`, `/readyz` and `make prod-smoke`.
3. If the new version applied a migration that the old image cannot read, restore the
   pre-release backup and then run the old image.
4. Do not rebuild an image from a branch for a rollback; use the tested digest.

## 8. Common failures

| Symptom | First check | Action |
|---|---|---|
| `Bind for 0.0.0.0:8000 failed` | `ss -ltn 'sport = :8000'` | stop the other process/project, then `make prod-up` |
| `db` unhealthy | `logs db` | check `.env.prod`, disk space, Postgres logs; do not delete the volume |
| migrate exits non-zero | `logs migrate` | fix the cause, backup, re-run `make prod-migrate` |
| login 401 | seed and `DEMO_MODE` | run `make seed`; a disabled HR user cannot sign in |
| login 423/429 | `Retry-After` | the account/IP is rate limited; wait, do not hammer |
| offline banner | `OFFLINE=1` | expected without an LLM key; deterministic fallback is active |
| `/readyz` 503 | DB connectivity/migrations | see sections 2 and 3 |
| documents 403/404 | volume and manifest | check `documents_data`, template manifest and permissions |
| disk full | `docker system df`, `df -h` | prune old images/backups; the app is read-only except `/tmp` and documents |
| permission denied on documents | volume ownership | the app runs as UID 10001; fix the volume ownership, do not run as root |
| digest mismatch | `docker compose config`, `.env.prod` | pin the tested digest; do not use `latest` |

## 9. Incident

1. Stop exposure: `make prod-down` (or remove the published port) and keep the volumes.
2. Revoke the exposed credential/token and rotate `SECRET_KEY`/database password.
3. Preserve `logs app`, `logs db`, the compose config (secrets redacted), the current dump
   and the checksums before cleanup.
4. Record scope, timeline and remediation in the delivery log; do not rewrite public history.
5. Report a vulnerability through `SECURITY.md`, never in a public issue.

## 10. Review evidence

Collect: `docker compose -f compose.prod.yaml --env-file .env.prod config` output (secrets
redacted), `docker compose ps`, `logs app`, `/healthz` + `/readyz` + `/version` responses,
`make prod-smoke` output, the backup/restore log with the audit-chain result, SBOM, image
digest/provenance, and the git SHA. Mention anything not checked.

## 11. Cleanup

```bash
make prod-down
docker compose -f compose.prod.yaml --env-file .env.prod down -v   # removes db/documents volumes
```

`down -v` deletes the demo database and documents. Do not remove evidence before the review
is complete.

## 12. Time-boxed Azure demo (T26)

The Azure demo is separate from the local production harness. It is a synthetic, public,
time-boxed environment on Azure Container Apps; see ADR-0018 and `SPEC/19` §1.1a.

1. Bootstrap once with the owner's Azure login:

   ```bash
   ./scripts/azure/bootstrap.sh
   ./scripts/azure/setup_github.sh   # creates GitHub environment azure-demo and secrets
   ```

   This creates the resource group, OIDC identity, roles, and the $2 monthly budget. The
   generated non-secret identity values are written to the gitignored
   `var/azure/azure-demo.env`; the GitHub secrets are written directly to the environment.
2. Deploy from GitHub Actions with `workflow_dispatch`:

   ```bash
   gh workflow run cd-azure.yml \
     -f operation=deploy \
     -f image=ghcr.io/dkovalchuk/staffloop@sha256:<digest>
   ```

   Use the digest from the release notes; do not rebuild for Azure. The workflow creates or
   updates the environment and app, renders the waiting page from the checked-in i18n
   catalogs, uploads it to the storage static website, and runs smoke checks.
3. The app and database are ephemeral and scale to zero. The waiting page is the entry URL;
   it shows the observable startup stage and then opens the app. The app's default Container
   Apps FQDN is stable while the environment exists.
4. Keep the demo for at most 4–5 days. The budget guard runs daily and can be invoked
   manually in dry-run mode; it deletes the resource group at $2 actual month-to-date cost.
   Azure cost data and Azure Budgets are delayed, so this is a best-effort ceiling.
5. Destroy immediately after the demo:

   ```bash
   gh workflow run cd-azure.yml -f operation=destroy
   ```

The OIDC identity, budget, and GitHub environment are bootstrapped once. The app contains no
secrets; the GitHub environment holds `POSTGRES_PASSWORD` and `STAFFLOOP_SECRET_KEY`. The
PostgreSQL sidecar and document storage are intentionally ephemeral: after scale-to-zero the
next wake restores the demo seed.

## Known limitations

- One app instance; there is no horizontal scaling, no shared rate-limit store and no
  in-process scheduler in Tier-0.
- Loopback HTTP only; TLS and external identity providers are out of scope.
- No external telemetry, log shipper, Prometheus or Grafana; logs are local stdout and
  `/metrics` is for local inspection.
- The database and documents volumes are the only persistent state; backups are the recovery
  path.
