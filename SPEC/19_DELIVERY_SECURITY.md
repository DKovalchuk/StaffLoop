# 19 — Delivery and Security

**Status:** Phase 1 amendment (2026-12-12). The repository is public and source-available
under PolyForm Noncommercial 1.0.0 (ADR-0017). The Phase 0 private-repository text below is
superseded where it conflicts; the local harness and no-public-demo rules remain,
except for the time-boxed synthetic Azure demo in T26/ADR-0018.
**SPEC_VERSION:** 1.3.0
**Owner:** W6 (QA/delivery). Phase 1 owners: T01 (CI/compose skeleton), T13 (prod harness,
backup/restore, runbook), T14 (release, security, AGENT_RUN), T26 (time-boxed Azure demo).
**Related:** `00_INDEX.md`, `08_NFR.yaml` (security/reliability/supply chain/delivery),
`docs/engineering/CI_CD.md`, `docs/engineering/PROD_HARNESS.md`,
`docs/engineering/RELIABILITY.md`, `docs/engineering/OBSERVABILITY.md`,
`docs/legal/IP.md`, `docs/DECISIONS.md` (D-12, D-17, D-18), `SPEC/04_API.yaml`.

If this document and `08_NFR.yaml` or the engineering docs disagree, the NFR/engineering docs
win for configuration values; this document owns the delivery/security acceptance detail.

---

## 1. Delivery model

StaffLoop is delivered as a **public source repository + local production-like Docker Compose
harness + release bundle**, not as a public service.

| Aspect | Decision |
|---|---|
| Repository | public GitHub `DKovalchuk/StaffLoop`; default branch `main`; PolyForm NC 1.0.0 |
| Delivery | local `compose.prod.yaml` on the reviewer's machine; no real staging; the time-boxed synthetic Azure demo (T26/ADR-0018) is the only public-demo exception |
| Registry | public GHCR for the demo image (T26/ADR-0018), digest-pinned; local compose remains digest-pinned |
| Data | synthetic only; demo seed is explicit |
| Runtime | Python 3.15, FastAPI, PostgreSQL 16, one app process for the demo |
| Offline | all Tier-0 flows work with `OFFLINE=1` and no LLM keys |
| Telemetry | none external; OTel off by default; logs/metrics stay local |
| Reviewer access | public source read and public image pull; fallback release bundle |
| License/IP | owner retains copyright; PolyForm Noncommercial 1.0.0; source-available, not OSI open source |

The deliverable is "a reviewer can clone/pull, run compose, seed, smoke, reset, and verify the
three flows offline, then audit the claims against the repository." It is **not** a claim of
production readiness, uptime, scale, or compliance certification.

### 1.1a Time-boxed Azure demo (T26)

| Aspect | Decision |
|---|---|
| Lifetime | 4–5 days maximum, then `destroy`; no SLA or uptime promise |
| Platform | Azure Container Apps Consumption: one app with an application container and an ephemeral PostgreSQL 16 sidecar; 0–1 replicas; no VNet or Log Analytics |
| Data | synthetic seed only; ephemeral disks and database; data resets after scale-to-zero |
| Address | default Container Apps FQDN plus a separate static waiting page on Azure Storage; custom domain is out of scope |
| Registry | public GHCR image pinned by digest; no registry secret |
| CD | manual `workflow_dispatch` deploy/destroy from GitHub; OIDC; no deploy or release on merge |
| Release | manual tag or `workflow_dispatch`; the lead owns tag/GitHub Release actions |
| Cost | $2/month resource-group budget with alerts; best-effort cost guard; no always-on compute |
| Security | public synthetic demo; demo mode/offline; no real PII, secrets, telemetry, or outbound LLM calls |

The demo is removed with the resource group. If the public image or public demo becomes
unacceptable, T26 is reverted or the image is made private with ACR/registry credentials
under a new ADR. The local harness remains the authoritative delivery contract.

### 1.1 Release artifacts

| Artifact | Purpose |
|---|---|
| Source at tag `v0.1.0` | code, `SPEC/`, `specs/features/`, `config/`, docs |
| `AGENT_RUN.md` | pinned run/inspection instructions for the reviewer |
| `compose.prod.yaml` + `.env.prod.example` | local harness, digest-pinned images |
| Image `ghcr.io/dkovalchuk/staffloop@sha256:<digest>` | runnable app image |
| `sbom.cdx.json` / image SBOM | dependency/component inventory |
| `SHA256SUMS` | checksums for release assets |
| Provenance attestation | build origin/inputs (GitHub attestations) |
| `README.md`, `README.ru.md`, `SECURITY.md`, `CONTRIBUTING.md`, `LICENSE`, `LICENSE_STATUS.md` | project/security/license docs |
| Demo video and raw manifest | Tier-0 demo evidence (T15) |
| Source/image tarball fallback | if GitHub/GHCR access is unavailable |

Artifacts are attached to the GitHub Release; the release notes state the commit, image
digest, test/scan status, and known limitations. No artifact contains `.env`, keys, tokens, or
real personal data.

---

## 2. Public repository and access control

### 2.1 Repository settings

| Setting | Value |
|---|---|
| Visibility | **Public** |
| Default branch | `main` |
| Local git identity | `Dmitry Kovalchuk` (configured in local git; e-mail intentionally not reproduced here) |
| Merge strategy | squash; delete branch after merge |
| Force push to `main` | disabled |
| Direct pushes to `main` | disabled |
| Required checks | lint, type, unit, integration, acceptance, coverage, spec-lint, i18n-lint, security, e2e |
| Branch freshness | required (up-to-date before merge) |
| Conversation resolution | required |
| Approvals | 0 until a second maintainer exists; admin bypass is logged and reviewed |
| Tags | `v*` protected; release from `main` only |
| Actions permissions | default read-only; workflow-specific minimal; no `pull_request_target` |
| Action pinning | every action by full commit SHA |
| Dependabot | alerts enabled for `uv` and GitHub Actions (free for public repositories) |
| CodeQL / secret scanning | available on the public Free plan; enable in T14 and claim only after it runs |
| License file | PolyForm Noncommercial 1.0.0 (`LICENSE`, `LICENSE_STATUS.md`) |

Branch protection rules are configured by the owner/lead; W6 does not create them in Phase 0.
The required-check list must match `docs/engineering/CI_CD.md`; a check is never made
non-required to merge a red PR.

**Plan note (2026-12-12):** the repository is public, so classic branch protection and GitHub
secret scanning/CodeQL are available on the Free plan. The lead confirms the protection is
configured after the visibility change; until then the `docs/engineering/BRANCHING.md`
fallback applies: no direct pushes by convention, a PR and CI on every change, and lead review.
Actions minutes on the Free plan are limited, so path filters, concurrency and caches remain
mandatory as described in `CI_CD.md`.

### 2.2 Reviewer: public read and package access

- The source, issues, releases, and specifications are public; no collaborator invite or PAT is
  required to read them.
- Private GHCR images still need a `read:packages` token (below); public source access does not.
- The reviewer cannot push, merge, change settings, or read Actions secrets; a public repository
  does not grant write access.
- If a temporary write collaborator is ever needed for review triage, remove it after review and
  record the date in the delivery log.

### 2.3 Reviewer: fine-grained personal access token (private GHCR only)

The token is used only to pull private GHCR images; public source read needs no token. If
GitHub/GHCR access is not possible, use the bundle fallback in §2.5.

| Property | Value |
|---|---|
| Type | **Fine-grained PAT** (not a classic PAT, not a GitHub App) |
| Resource owner | `DKovalchuk` (the repository owner) |
| Repository access | **Only select repositories → `DKovalchuk/StaffLoop`** |
| Repository permissions | **Contents: Read**, **Packages: Read**, **Metadata: Read** (mandatory) |
| No other permissions | No Actions, Issues, Pull requests, Administration, Secrets, Variables, Webhooks, Workflows, Members, Pages, or org permissions |
| Organization access | None; no SSO/org approval path |
| Expiry | **7 days** from issue |
| Storage | Reviewer's password manager; never in the repo, shell history, URL, screenshot, or chat |
| Transport | HTTPS only; credential helper or `GIT_ASKPASS`; `docker login --password-stdin` |
| Revocation | Revoke immediately after review (or on incident); confirm the token no longer authenticates |
| Audit | Record issue date/time, expiry, scope, reviewer, revocation date/time |

Safe usage patterns (documented in `AGENT_RUN.md`; not executed in Phase 0):

```bash
# Do not put the token in the URL or command line.
export GH_TOKEN="$(cat ~/.config/staffloop/reviewer-token)"   # 0600 file, outside repo
git -c credential.helper='!f() { echo "username=x-access-token"; echo "password=$GH_TOKEN"; }; f' \
  clone https://github.com/DKovalchuk/StaffLoop.git
printf '%s' "$GH_TOKEN" | docker login ghcr.io -u <reviewer-github-user> --password-stdin
unset GH_TOKEN
```

Forbidden: `git clone https://<token>@github.com/...`, echoing the token, pasting it into an
issue/PR/chat, committing it, baking it into an image, or using a classic PAT with broad
scopes. `AGENT_RUN.md` states these prohibitions explicitly.

### 2.4 Token incident response

1. Revoke the token in GitHub settings immediately.
2. Remove the collaborator if the account is suspected.
3. Invalidate GHCR access (token revocation covers it) and rotate any other exposed secret.
4. Check audit/security logs for clone/pull/package activity during the exposure window.
5. Record the incident, scope, and remediation in the delivery log; do not rewrite public
   history as a substitute for rotation.
6. Re-issue a new 7-day token only if the review must continue.

### 2.5 Fallback: release bundle

If the reviewer cannot use GitHub/GHCR (plan restrictions, network, org policy), deliver:

- source archive at the release commit;
- app image archive (`docker save`) or a digest-pinned image from another private registry;
- `compose.prod.yaml`, `.env.prod.example`, `AGENT_RUN.md`;
- SBOM, provenance attestation, `SHA256SUMS`;
- demo video + raw manifest.

The bundle is transferred through a private channel; the reviewer verifies every SHA-256
before loading. The bundle is not a public distribution and creates no license right.

---

## 3. `AGENT_RUN.md` outline

`AGENT_RUN.md` is the reviewer-facing runbook. It is authored in T14 and pinned to the
release commit/digest; it must not contain secrets.

| Section | Content |
|---|---|
| 1. Purpose and scope | what the reviewer can verify; what is explicitly not claimed (production, SLA, real data) |
| 2. Pinned identity | repo URL, tag `v0.1.0`, commit SHA, image `ghcr.io/dkovalchuk/staffloop@sha256:<digest>`, `SPEC_VERSION`, build date |
| 3. Prerequisites | Docker Engine/Compose version, 8 GB RAM, free ports, Git, optional `gh`/cosign; no Python required to run |
| 4. Access | read-only collaborator, fine-grained PAT scope/expiry; **never print tokens or `.env`** |
| 5. Pull | `docker pull` the digest-pinned image; verify digest; optional `cosign` verification |
| 6. Configure | copy `.env.prod.example` → `.env.prod`, set local-only values; no real secrets; demo defaults |
| 7. Start | `make prod-up` or `docker compose -f compose.prod.yaml up -d`; expected services/health |
| 8. Migrate/seed | `make prod-migrate`, explicit `make demo-seed`; reset with `POST /demo/reset` or UI |
| 9. URLs | `http://127.0.0.1:8000`; `/healthz`, `/readyz`, `/version`, `/metrics` (internal) |
| 10. Demo accounts | synthetic personas and roles; no passwords in the file if the demo switcher is used; no real PII |
| 11. Verify | the smoke checklist, three flows, HR anchor, trace, offline run, exports, backup/restore |
| 12. Offline | `OFFLINE=1` expectations; no keys; degradation behavior; how to prove no egress |
| 13. Evidence | where to find tests, coverage, SBOM, provenance, checksums, demo manifest |
| 14. Troubleshooting | db not healthy, migration failed, seed missing, port conflict, digest mismatch, login disabled, offline banner expected |
| 15. Stop/cleanup | `make prod-down`; volume removal warning; how to preserve evidence |
| 16. Security constraints | no secrets in commands/logs; localhost binding; do not expose ports; demo mode only |
| 17. Known limitations | Tier-1 omissions, no PDF, no real SSO/CNAS, no staging, synthetic data |
| 18. Support/contact | owner/reviewer channel; incident/token revocation contact |
| 19. License status | public, PolyForm Noncommercial 1.0.0, owner retains copyright; not OSI open source |
| 20. Provenance | commit, digest, SBOM hash, provenance attestation reference |

Acceptance: a reviewer who has never seen the project can start the harness, seed, pass the
smoke test, and find the evidence without asking for a secret.

---

## 4. `compose.prod.yaml` service and security contract

Phase 0 does not create `compose.prod.yaml`; W7/T13 implement it. This is the normative
contract.

### 4.1 Services and topology

```
reviewer host (127.0.0.1)
   │  published port 8000 (loopback only)
   ▼
[app] ── internal network ── [db]
   │                            ▲
   └── one-shot [migrate] ──────┘
```

| Service | Image | Command / role | Published | Restart | Depends on |
|---|---|---|---|---|---|
| `db` | `postgres:16` pinned by digest | PostgreSQL 16, named volume `db_data` | none | `unless-stopped` | — |
| `migrate` | app image pinned by digest | `alembic upgrade head`; one-shot | none | `"no"` | `db` healthy |
| `app` | app image pinned by digest | ASGI server + scheduler, one process for demo; named volume `documents_data` | `127.0.0.1:8000:8000` | `unless-stopped` | `migrate` completed successfully; `db` healthy |

No `redis`, no queue broker, no reverse proxy in Tier-0. No `docker.sock`, no host bind
mounts, no privileged mode, no host network. The app has no outbound network in the offline
profile.

### 4.2 Container hardening (app/migrate; db where the image permits)

| Control | Implementation | Verification |
|---|---|---|
| Non-root user | app and migrate UID/GID `10001:10001`; db runs as `postgres` (non-root) | `docker inspect` user; process check |
| Read-only root filesystem | `read_only: true` for app/migrate; db read-only where the official image permits, with writable data volume + tmpfs (documented exception otherwise) | `docker inspect`; write attempt fails |
| tmpfs | `/tmp` (app/migrate); `/var/run/postgresql` and `/tmp` (db) | mount check |
| Capabilities | `cap_drop: [ALL]`; add none | `docker inspect` |
| Privilege escalation | `security_opt: ["no-new-privileges:true"]` | inspect; exploit test |
| PIDs limit | `pids_limit` (app 256, db 512, migrate 128; sample) | inspect |
| Resources | CPU/memory limits (app 1.0 CPU/1 GB; db 2.0 CPU/1 GB; migrate 0.5 CPU/512 MB; sample) | `docker stats`; OOM test |
| Ports | only `127.0.0.1:8000` published; db/migrate none | `ss -lntp`; no `0.0.0.0` |
| Networks | `backend` network `internal: true`; no extra egress | `docker network inspect` |
| Volumes | named `db_data`; named `documents_data` mounted writable for immutable documents | inspect; no host path |
| Docker socket | not mounted | inspect/grep |
| Logging | `json-file` with `max-size: 10m`, `max-file: 3` | inspect |
| Restart | `unless-stopped` for long-running; migrate `no` | inspect |
| Stop grace | ≥30 s for app/db | inspect |
| Healthchecks | db `pg_isready`; app `/healthz`; readiness `/readyz` | `docker compose ps`, probe |
| Init | `init: true` where useful (PID 1 reaping) | inspect |
| Image provenance | digest-pinned private GHCR; no `latest` | compose grep; digest check |

If the official PostgreSQL image cannot satisfy read-only rootfs on the chosen version, the
exception is documented with the exact mount and reason in `PROD_HARNESS.md`; the exception
must not weaken the app container. The default is to satisfy the control.

### 4.3 Environment and secrets

- `.env.prod.example` contains names/safe defaults only: `POSTGRES_DB`, `POSTGRES_USER`,
  `POSTGRES_PASSWORD`, `SECRET_KEY`, `APP_PORT`, `OFFLINE`, `LOG_LEVEL`, `LOG_LLM`,
  `OTEL_ENABLED`, `DOCUMENT_STORAGE_PATH`, `SESSION_COOKIE_SECURE`, and `DEMO_MODE` for the
  demo harness. AI mode adds `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`
  (local `.env` only).
- `.env.prod` is gitignored, `chmod 600`, owned by the reviewer; never committed, never baked
  into the image, never printed by compose (`docker compose config` may show values — the
  runbook says redact).
- Secrets come from env/file; no secret in the image, command line, build args, or logs.
- The app refuses to start in prod-harness with the example/default `SECRET_KEY` or
  `POSTGRES_PASSWORD`.
- `DEMO_MODE=1` is required for demo endpoints; otherwise `/demo/*` returns 404 and no demo
  panel renders.
- `OFFLINE=1` is the default; AI mode requires explicit keys and is never enabled in CI.

### 4.4 Health, migration, and startup order

- `db` healthcheck: `pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"`.
- `migrate`: runs `alembic upgrade head`; exits 0; second run is a no-op; one Alembic head.
- `app`: starts only after migrate completes successfully; `/healthz` is liveness (process),
  `/readyz` checks DB connectivity and migration head; `/version` exposes product, contract
  and schema versions, commit, build time, environment, offline and AI state without
  secrets; the image digest is published in the GitHub Release.
- A failed migration blocks the app start; compose logs show the failure; the runbook gives
  the rollback/restore path.
- The demo seed is explicit (`make demo-seed`), not automatic in prod-harness. `POST
  /demo/reset` is the in-app reset.

### 4.5 Resource and log defaults

| Setting | App | DB | Migrate |
|---|---|---|---|
| `cpus` | 1.0 | 2.0 | 0.5 |
| `mem_limit` | 1g | 1g | 512m |
| `pids_limit` | 256 | 512 | 128 (sample) |
| `shm_size` | — | 256m | — |
| log rotation | 10m × 3 | 10m × 3 | 10m × 3 |

These are demo defaults from `docs/engineering/PROD_HARNESS.md`, not production sizing. Adjust only with a documented reason.

### 4.6 Make targets and smoke

Required targets (T13):

```text
make prod-up        # compose up -d, wait for healthy
make prod-down      # compose down (volumes preserved unless explicitly removed)
make prod-migrate   # alembic upgrade head
make demo-seed      # explicit synthetic seed
make prod-smoke     # pytest -m prod_smoke against the running harness
make prod-backup    # pg_dump + checksum
make prod-restore   # restore into a fresh DB/volume, verify
```

`make prod-smoke` checks: `/healthz`, `/readyz`, `/version`, login for each role, demo reset,
three flows, trace, exports, offline banner. It fails fast and prints a `request_id` on error.

---

## 5. Offline guard and no telemetry

### 5.1 Offline contract

| Variable / control | Value |
|---|---|
| `OFFLINE` | `1` by default in demo/prod-harness/tests; `0` only for explicit AI mode |
| `LLM_PROVIDER` | `none` in offline mode |
| Keys | absent in offline mode; local `.env` only in AI mode |
| Outbound allow-list | empty in offline mode; AI mode allows only the configured provider |
| Enforcement | block at the HTTP client layer (all outbound clients), not only at call sites |
| UI | persistent `#banner-stack` notice; NL box replaced by form; CV manual entry |
| `/version` | `offline: true`, `ai: disabled`, no secrets |
| Tests | `OFFLINE=1` integration/e2e (AC-07), socket guard, `respx` no-route assertion; `08_NFR` names `pytest -m offline`, which must be registered in T01 |

### 5.2 Degradation matrix

| Capability | Offline behavior | Must still work |
|---|---|---|
| NL intake | structured form; no textarea | validation, routing, request creation |
| CV parsing | manual profile form; seeded citation profile only if labelled | candidate, slots, scorecards, offer |
| Summaries | deterministic template | trace, decision, document |
| Inbox prioritisation | deterministic heuristic | manager decision |
| Translation drafts | unavailable, no error | UI locales and documents |
| Policy/balances/dates/compensation | unchanged | all AC |
| Documents/exports | unchanged | DOCX/CSV/dossier |
| Notifications/reminders | outbox, local | deadlines |

No provider error string is shown to the user; the degraded state is normal, not an error.

### 5.3 No telemetry

- No external analytics, crash reporting (Sentry), CDN, remote fonts, or third-party scripts.
- OTel is Tier-1 and off (`OTEL_ENABLED=0`); no collector is required.
- `/metrics` is Prometheus text, internal/loopback only; logs are JSON and local; audit is
  local.
- The only permitted outbound call is the configured LLM provider in explicit AI mode.
- Dependency/security scans run in CI, not in the running app.

### 5.4 Verifying "no egress"

- Unit/integration: `respx`/socket guard fails on any unexpected outbound request.
- Compose: `backend` network is `internal: true`; app/db publish no outbound route; only the
  loopback port is published.
- AI mode: provider host is the only allow-list entry; DNS/HTTP timeout tested; circuit
  breaker falls back to offline.
- Evidence: test names/logs and `docker network inspect` output in the release evidence.

---

## 6. GHCR, digest pinning, SBOM, and provenance

### 6.1 Image and tags

| Item | Value |
|---|---|
| Registry | `ghcr.io` private |
| Image | `ghcr.io/dkovalchuk/staffloop` |
| Tags | `v0.1.0` (release), `sha-<short>` (commit); no `latest` in compose |
| Compose reference | `image: ghcr.io/dkovalchuk/staffloop@sha256:<64-hex>` |
| Platform | `linux/amd64` for the demo; multi-arch is Tier-1 |
| Pull auth | reviewer fine-grained PAT with **Packages: Read**; `docker login --password-stdin` |
| Visibility | private; no anonymous pull |
| Retention | keep the release digest and the current `sha-` image; prune untagged builds |

### 6.2 Build and release (T14)

- Buildx builds the app image from a clean tag; base images pinned by digest; no build tools
  in the runtime layer; no secrets in layers.
- Push to private GHCR with `packages: write` (release workflow only); provenance
  `mode=max`; SBOM generated.
- Release assets: source archive, image digest, `SHA256SUMS`, SBOM, provenance reference,
  compose file, `AGENT_RUN.md`, notes, demo links.
- Cosign keyless signing is optional/Tier-1 (`08_NFR.yaml`); if used, attach verification
  instructions and do not claim it if it was not run.
- No `latest` tag in production-like compose; rollback selects a previous digest.

### 6.3 SBOM and provenance

| Artifact | Tool / format | Where |
|---|---|---|
| Python SBOM | CycloneDX (`cyclonedx-py environment -o sbom.cdx.json`) | release assets |
| Image SBOM | buildx/Syft CycloneDX | release assets/attestation |
| Provenance | GitHub build attestation (`mode=max`) | GitHub attestations/`cosign` optional |
| Checksums | `sha256sum` for source archive, image tar, SBOM, compose, AGENT_RUN | `SHA256SUMS` |
| Verification | `docker buildx imagetools inspect`; `docker pull ghcr.io/dkovalchuk/staffloop@sha256:<digest>`; `sha256sum -c`; optional `cosign verify-attestation` | `AGENT_RUN.md` |

No SLSA certification level is claimed; the attestation records the build inputs/origin. SBOM
generation and image builds are **not** performed in Phase 0.

### 6.4 Supply-chain controls

- Base images pinned by digest; Python lock file with hashes; Node only for the Tailwind build
  with `package-lock.json`.
- GitHub Actions pinned by full SHA; minimal permissions; no `pull_request_target`; no
  untrusted script from fork PRs with secrets.
- Dependabot alerts; no auto-merge of major upgrades without review.
- Public-repo capability: CodeQL and GitHub secret scanning are available on the public Free
  plan and should be enabled by T14; the OSS substitute scans remain in force. Do not claim them
  until enabled. Historical caveat:
  gitleaks, bandit, semgrep, trivy, pip-audit, and Dependabot. Enable CodeQL only if the org
  has the add-on.
- Dependency policy: avoid GPL/AGPL; check fonts/icons licenses; record exceptions.

---

## 7. Secrets management

| Concern | Rule |
|---|---|
| Repository | `.env` ignored; `.env.example`/`.env.prod.example` only placeholders; no secret in history |
| Local | `.env` / `.env.prod` mode 600; outside git; not in shell history; not in screenshots |
| CI | no LLM keys, no production secrets; release uses protected Environment and `GITHUB_TOKEN` with minimal permissions |
| Docker | no secrets in build args/layers; build secrets only if required, never copied into the final image |
| LLM keys | local `.env` only; redacted in logs; `LOG_LLM=0`; never logged even in AI mode |
| Session/DB | `SECRET_KEY` and `POSTGRES_PASSWORD` generated locally; app refuses example/default values |
| Reviewer PAT | 7-day fine-grained token, read-only scopes, revoked after review; never printed |
| Scanning | gitleaks on the checked-out tree in CI; a finding blocks merge and is rotated immediately; history is not rewritten as the fix |
| Incident | revoke/rotate, audit, record; no secret in an issue/PR/chat |

`SECURITY.md` states the reporting path, supported versions, and that demo data is synthetic.
No secret is stored in fixtures, golden files, test snapshots, or the demo manifest.

---

## 8. PII minimization and privacy

| Data | Handling |
|---|---|
| Demo data | 100% synthetic; no real CVs, names, e-mails, phones, IDNP, addresses, medical records |
| Logs | JSON fields per `08_NFR`; no names, e-mails, IDNP, diagnosis, prompts, keys; `request_id`/`trace_id` only |
| Medical | no diagnosis stored; certificate reference restricted; accountant sees category/pay code only; company calendar masks |
| Audit | actor IDs, action, entity, before/after JSON; no medical text, no secrets; hash chain |
| LLM prompts | redacted by default; no full CV/medical text; structured outputs only; citations; `LOG_LLM=0` |
| Documents | access-controlled; dossier ZIP manifest; SHA-256; immutable; no PDF in Tier-0 |
| Exports | `pontaj`/`borderou` columns only; no medical details; CSV formula-injection protection |
| Backup | contains synthetic data only in the demo; protect the backup file, encrypt at rest, checksum |
| Telemetry | none; no analytics/crash reporting; `docs/DECISIONS.md` D-13 |
| Retention | demo data only; `POST /demo/reset` restores seed; release bundle excludes `.env` and user data |

IDNP is masked in the UI (`••••••••1234`) and never in logs. Salary is visible only in
offer/CIM context. A reviewer screenshot must be synthetic; no real person or customer data.

---

## 9. Threat model

### 9.1 Assets

- candidate/employee PII (synthetic in the demo), medical absence details, documents, audit
  trail, policy/legal configuration;
- sessions, CSRF tokens, agent tokens, demo operator capability;
- reviewer PAT, GHCR package, source repository, release artifacts;
- host Docker daemon/volume, build supply chain.

### 9.2 Actors and trust boundaries

| Actor | Trust |
|---|---|
| Anonymous internet | untrusted; no public exposure |
| Employee/manager/HR/accountant/director/owner | authenticated, role-scoped, least privilege |
| Candidate token holder | scoped to one offer, time-limited |
| Agent token | scoped, two-phase, `on_behalf_of`, revocable |
| Reviewer | read-only, private network |
| Demo operator | local, `DEMO_MODE=1`, owner/director |
| LLM provider | untrusted output; data-minimized; never authoritative |
| Supply chain | pinned, scanned, attested |

Trust boundaries: browser↔app (localhost HTTP for the demo; TLS only if ever exposed), app↔DB
(internal network), app↔LLM (only AI mode), host↔container (hardened), GitHub↔reviewer (PAT),
build↔registry (OIDC/attestation).

### 9.3 STRIDE summary

| Threat | Scenario | Mitigation | Verification |
|---|---|---|---|
| Spoofing | stolen session; HR disabled account login; candidate token replay | signed cookie, rotation, 423 disabled, one-time token, CSRF | auth/session tests, e2e |
| Tampering | edit audit/trace; alter policy; ZIP/CSV/DOCX injection | append-only hash chain, immutable policy versions, escaping, formula prefix, path checks | audit tamper test, injection tests |
| Repudiation | "I did not approve" | audit actor + delegation rule + trace; human decisions recorded | audit/decision tests |
| Information disclosure | IDOR documents/dossier; accountant medical; logs/PII; PAT leak | RBAC/ABAC, 404 masking, medical minimization, log redaction, 7-day PAT | authz matrix, log/PII tests |
| Denial of service | oversized upload/form; login brute force; container resource exhaustion | input limits, rate limiting, pids/mem/cpu limits, timeouts | limits/timeouts tests |
| Elevation of privilege | self-approval; agent token escalation; demo endpoint abuse | SoD, scoped tokens, `DEMO_MODE` + loopback + owner/director, two-phase confirm | RBAC/SoD tests, endpoint tests |
| Supply chain | malicious dependency/image/action | pinned digests/SHAs, SBOM, provenance, scans, private registry | CI evidence; no unverified claim |
| Host breakout | privileged container, docker.sock, host mount | non-root, read-only, cap_drop, no socket/mount, internal network | compose inspect test |

### 9.4 Key attack paths and mitigations

1. **Demo endpoints exposed** → bind app to loopback; `DEMO_MODE=1` only; endpoints return 404
   otherwise; owner/director + CSRF/idempotency; no self-disable; no public URL.
2. **Reviewer PAT leakage** → fine-grained, one repo, read-only, 7 days, secure storage,
   revoke after; no token in URL/history; incident response.
3. **Prompt injection via CV/NL** → LLM output is data; citations; server re-validates facts;
   no tool execution from model; no approval/eligibility by LLM; offline fallback.
4. **Document/CSV/ZIP injection** → escaped DOCX fields, CSV formula prefix, ZIP path
   validation, manifest verification, no filename header injection.
5. **IDOR / role confusion** → server-side RBAC/ABAC on every route/tool; 404 for sensitive
   existence; SoD; delegation explicit; accountant masking.
6. **Audit tampering** → hash chain + immutable table; verify endpoint; tests break chain.
7. **Container escape** → non-root, read-only rootfs, cap_drop, no-new-privileges, no socket,
   no host mounts, internal network, image scan.
8. **Supply-chain compromise** → digest/SHA pins, private GHCR, provenance/SBOM, scans,
   Dependabot, no `pull_request_target`.
9. **Backup theft** → synthetic data, restricted file mode, encryption at rest, checksum,
   same access controls as the DB.
10. **Data leakage in logs/screenshots** → redaction, no PII fields, synthetic demo, review.

### 9.5 Residual risks and accepted limitations

- The reviewer's local host and Docker daemon are trusted; a compromised host defeats the
  container controls.
- No real SSO/MFA, CNAS/CNAM integration, e-sign, HA/DR, or public TLS; these are out of scope.
- Public repos can enable CodeQL/secret scanning; the substitute scans remain required until they are enabled. Historical private-repo caveat: Free/Pro private repos lack them; the OSS scans remain in force.
- The LLM provider (AI mode) sees redacted prompts; no provider-side guarantee.
- Local demo has no real SLA; RPO/RTO are documented demo targets, not guarantees.
- Human error remains possible; the audit/trace and review process are the controls.

### 9.6 Out of scope

Public internet exposure, multi-tenancy, regulatory certification, real payroll, real
identity documents, real candidate data, penetration-test sign-off, 24/7 operations, and
production incident SLAs.

---

## 10. Backup and restore

### 10.1 Scope and policy

| Item | Value |
|---|---|
| Data | PostgreSQL (`db_data`) + generated documents (`documents_data`) |
| Method | `pg_dump -Fc` (custom format) + `documents_data` archive; `sha256sum` for each |
| Frequency | before every release/migration and after the demo seed if the reviewer wants a snapshot; demo has no scheduled production backup |
| Retention | last 3 manual/demo backups; release backup attached to the release evidence |
| Encryption | host-level/at-rest encryption; backup file mode 600; not in git |
| Off-host | optional for the demo; not claimed |
| RPO | last successful backup (demo) |
| RTO | ≤15 minutes for the demo dataset (target, not SLA) |
| Verification | restore into a fresh DB/volume; verify counts, audit chain, document SHA-256, smoke |

### 10.2 Backup procedure (T13; not executed in Phase 0)

```bash
BACKUP="backups/staffloop_$(date -u +%Y%m%dT%H%M%SZ).dump"
docker compose -f compose.prod.yaml exec -T db \
  pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > "$BACKUP"
sha256sum "$BACKUP" > "$BACKUP.sha256"
# documents/immutable storage: archive the documents_data volume with tar (or the app export)
# and checksum it; a DB-only backup is incomplete for a documents-first product
```

The backup file and checksum are stored outside the repository, mode 600. A backup is not
valid until a restore has succeeded.

### 10.3 Restore and verification

1. Create a fresh database/volume; never restore over the live demo DB without a snapshot.
2. `pg_restore --no-owner --no-privileges -U <user> -d <database> backup.dump` into a fresh database (or the throwaway check database).
3. Restore documents; verify each file's SHA-256 against the manifest.
4. Run migrations if the backup predates the current head; a data migration must be
   idempotent.
5. Verify: row counts for core tables, `GET /admin/audit/verify` = OK, sample request trace
   replays, sample document hash matches, login/roles work.
6. Run `make prod-smoke`; record the restore evidence (timestamp, checksum, result).
7. If verification fails, keep the failed target for diagnosis, do not delete the source
   backup, and restore the previous known-good snapshot.

A restore test is part of T13/T14 acceptance; Phase 0 only defines it.

---

## 11. Smoke test and runbook outline

### 11.1 Smoke sequence (reviewer-facing)

| Step | Command / action | Expected |
|---|---|---|
| 1 | `make prod-up` | db healthy; migrate exits 0; app healthy |
| 2 | `curl -fsS http://127.0.0.1:8000/healthz` | 200 `{status: ok}` |
| 3 | `curl -fsS http://127.0.0.1:8000/readyz` | 200; DB/migration ready |
| 4 | `curl -fsS http://127.0.0.1:8000/version` | version/commit/spec/schema; `offline: true`; no secret |
| 5 | `make demo-seed` (if not seeded) | seed completes; `hr_user_active: false` |
| 6 | login each active role / role switcher | correct landing page; disabled HR persona |
| 7 | run hire, leave, offboarding; sick | flows complete; trace; documents |
| 8 | HR anchor | all flows complete with HR disabled |
| 9 | exports `pontaj`/`borderou` | CSV downloads; columns/pay codes |
| 10 | offline run | banner; form fallback; no egress |
| 11 | `make prod-backup` + restore into fresh DB | restore verified; audit chain OK |
| 12 | `make prod-smoke` | all checks pass; `request_id` on failure |

The smoke test is fast (<10 min) and does not require LLM keys. It is not a load test.

### 11.2 Runbook outline (`docs/runbook.md`, T13)

- Start/stop; ports; logs (`docker compose logs -f app`); health/ready/version.
- Migrate; seed; reset; clock; demo mode on/off; user toggle.
- Backup/restore; checksum; document volume; retention.
- Secret rotation (`SECRET_KEY`, DB password, reviewer PAT); token revocation.
- Rollback: previous digest + compatible migration; forward-only migrations; restore if the
  schema is incompatible.
- Common failures: db unhealthy, migration failed, seed missing, port 8000 busy, digest
  mismatch, login 423/401, offline banner expected, disk full, permission denied on volume.
- Incident: stop exposure, revoke token, rotate secrets, preserve logs, notify owner.
- Evidence collection for review: compose config (redacted), logs, health, smoke output,
  backup/restore log, SBOM, provenance, checksums.
- Cleanup: `make prod-down`; volume removal warning; do not delete evidence before review.

No runbook step claims execution in Phase 0.

---

## 12. Release and review checklist

- [ ] `v0.1.0` tag from `main`; CHANGELOG updated; SemVer valid; no `latest` in compose.
- [ ] All required checks green: lint, type, unit, integration, acceptance, coverage
      90/80/85/all AC, spec-lint, i18n-lint, security, e2e.
- [ ] `make verify` / `make verify-full` evidence attached; no skipped acceptance scenario.
- [ ] SBOM, provenance, checksums, image digest recorded; compose pins the digest.
- [ ] `AGENT_RUN.md` pins commit/digest; no token/`.env`; smoke steps reviewed.
- [ ] Reviewer collaborator read-only; PAT scopes/expiry correct; revocation scheduled.
- [ ] No secret, PII, real CV, telemetry, or `.env` in repo/image/artifacts.
- [ ] Offline run passes; no egress; `/version` shows offline/llm state.
- [ ] Backup/restore and prod smoke verified (T13/T14); evidence linked.
- [ ] `LICENSE` and `LICENSE_STATUS.md` present; PolyForm NC; no open-source claim; IP status documented.
- [ ] Known limitations and non-production nature stated in release notes.

The release notes must say "local demo harness" and must not claim production deployment,
public availability, certification, or measured savings.

---

## 13. License and IP

- `LICENSE` is PolyForm Noncommercial 1.0.0 with
  `Required Notice: Copyright (c) 2026 Dmitry Kovalchuk`; `LICENSE_STATUS.md` and
  `docs/legal/IP.md` record the owner and the source-available status. The project is not OSI
  open source.
- The copyright owner retains all rights; no ownership assignment is made. Commercial use,
  sublicensing, or transfer needs separate written permission.
- Public source is not a distribution license for private GHCR images or third-party assets;
  those keep their own terms.
- Third-party dependency/font/icon licenses are audited in T14; the policy prefers permissive
  licenses and avoids GPL/AGPL (`08_NFR.yaml`).
- No package publication or commercial distribution beyond the PolyForm Noncommercial terms.
- ADR-0017 supersedes ADR-0006; reopening requires an owner decision, not an agent edit.

---

## 14. Phase 0 boundaries and pending verification

Phase 0 produces no runtime code, no repository, no image, and no deployment. The following
are explicitly **not done** and must not be claimed:

| Item | Status | Owner |
|---|---|---|
| Create/push public repo | Done by the lead; visibility change after the license merge | Lead |
| Collaborator invite / PAT issue/revoke | Not done in Phase 0 | Lead/owner |
| `AGENT_RUN.md` authored | Planned T14 | T14 |
| `compose.prod.yaml` / Dockerfile / workflows | Not created in Phase 0 | T01/T13/T14 |
| Image build, GHCR push, digest | Not done | T14 |
| SBOM/provenance/checksums | Not generated | T14 |
| gitleaks/bandit/semgrep/trivy/pip-audit | Not run | T14 |
| `make prod-smoke` | Not run (harness does not exist) | T13 |
| Backup/restore test | Not run | T13 |
| Production/public deployment | **Never performed**; out of scope | — |
| Demo video | Not recorded | T15 |

### 14.1 Validation performed for this document (Phase 0, document-level)

| Check | Method | Result |
|---|---|---|
| PAT scopes match `08_NFR.yaml` | text comparison with `00_INDEX.md` and `08_NFR.yaml` | PASS: Contents/Packages/Metadata read, 7 days, revoke |
| Compose services match `PROD_HARNESS.md` | service list comparison | PASS: db + migrate + app; controls listed |
| OFFLINE/GHCR/SBOM/provenance required | coverage check against `08_NFR.yaml`/`00_INDEX.md` | PASS |
| No production-deployment claim | text search for claim language | PASS; nonexistent actions marked pending |
| No secrets/PII examples | review of examples | PASS; placeholders only |

`docs/engineering/CI_CD.md` and `PROD_HARNESS.md` are the implementation references; if a
value differs, the engineering document wins and this file is patched.

---

## 15. Requirements traceability (delivery requirements → this document)

| Requirement | Section |
|---|---|
| Public source read; private GHCR token 7 days/revoke (only for images) | §2 |
| `AGENT_RUN.md` outline | §3 |
| `compose.prod` services/security, health, limits, non-root, read-only, tmpfs, cap_drop, no socket/mounts, log rotation | §4 |
| `.env.prod.example`, make targets, smoke, backup/restore, runbook | §4.6, §10, §11 |
| OFFLINE guard, no keys, no telemetry | §5 |
| GHCR private, digest pinning, SBOM/provenance, checksums, cosign optional | §6 |
| Secrets, PII minimization | §7, §8 |
| Threat model | §9 |
| Backup/restore | §10 |
| Smoke/runbook | §11 |
| License/IP deferral | §13 |
| No claim of untested production deployment | §1, §12, §14 |
