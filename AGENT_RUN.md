# AGENT_RUN — reviewer runbook

Status: reviewer-facing instructions for the StaffLoop release. Owner: T14. It is pinned to
the release commit/digest; it never contains a secret, token, `.env` value or real personal
data. The full operator procedures are in [`docs/runbook.md`](docs/runbook.md); the harness
contract is in [`docs/engineering/PROD_HARNESS.md`](docs/engineering/PROD_HARNESS.md).

## 1. Purpose and scope

The reviewer can clone/pull the public source, run the local production-like Docker Compose
harness, seed the synthetic demo, pass the smoke test, reset the demo, and verify the three
lifecycle flows offline. StaffLoop is a local demo: it is **not** a production service and
makes no claim of uptime, scale, compliance certification or real-data processing.

## 2. Pinned identity

- Repository: <https://github.com/DKovalchuk/StaffLoop>
- Reference `main` for this document: `eafdb2f` (SPEC_VERSION 1.8.12, 2026-12-14)
- Release: tag `v0.1.0` (created by the lead after all gates); the tag's release notes carry
  the exact commit and image digest.
- Image: `ghcr.io/dkovalchuk/staffloop@sha256:<digest from the release notes>`.
- Image provenance: Buildx `provenance: mode=max`; SBOM generated in CI and attached to the
  release as `sbom.cdx.json`.

If the release tag or digest is not available yet, use the local image path in §7 and state
in the review that the digest-pinned promotion was not exercised.

## 3. Prerequisites

- Docker Engine with Compose v2 (`docker compose version`), 8 GB RAM, ~2 GB free disk.
- Git; `curl`; optional GitHub CLI (`gh`) and `cosign` (Tier-1 signing is not claimed).
- Free ports `8000` (prod harness) and `8001` (staging); Python is **not** required to run
  the harness.

## 4. Access and token rules

- The source, specs, issues and releases are public; reading them needs no token.
- Private GHCR images need a **fine-grained PAT**: resource owner `DKovalchuk`, repository
  access only `DKovalchuk/StaffLoop`, permissions **Contents: Read**, **Packages: Read**,
  **Metadata: Read**, expiry **7 days**, no other permissions or organisation access.
- Store the token in a `0600` file outside the repository or in a password manager, and use
  `docker login --password-stdin`. Never put it in a URL, shell history, screenshot, issue,
  PR, chat or log; revoke it immediately after the review or on incident.
- No secret goes into `.env.prod`, an image, a command line or the repository.

## 5. Pull and verify the image

```bash
echo "<digest from the release notes>"        # sha256:...
printf '%s' "$TOKEN" | docker login ghcr.io -u <reviewer-github-user> --password-stdin
docker pull ghcr.io/dkovalchuk/staffloop@sha256:<digest>
docker image inspect ghcr.io/dkovalchuk/staffloop@sha256:<digest> --format '{{.RepoDigests}}'
```

`docker buildx imagetools inspect ghcr.io/dkovalchuk/staffloop@sha256:<digest>` shows the
manifest digest. Cosign verification is optional and only if the release notes say it ran.

## 6. Configure

```bash
cp .env.prod.example .env.prod
chmod 600 .env.prod
openssl rand -hex 32                    # put the value in SECRET_KEY
# set POSTGRES_PASSWORD to a local-only value; keep OFFLINE=1 and DEMO_MODE=1 for the demo
```

`.env.prod` is gitignored and local-only. `docker compose config` prints values; redact
secrets before sharing it.

## 7. Start the harness

Digest-pinned release (after the tag):

```bash
export IMAGE="ghcr.io/dkovalchuk/staffloop@sha256:<digest>"
docker compose -f compose.prod.yaml --env-file .env.prod up -d
```

Local build (no release tag):

```bash
make prod-up                            # builds staffloop:prod, starts db/migrate/app
make demo-seed                          # explicit synthetic seed
make prod-smoke                         # read-only smoke: health/ready/version/metrics/login
```

Services: `db` (PostgreSQL 16), one-shot `migrate`, and `app` on `127.0.0.1:8000` only.
The app is non-root with a read-only root filesystem and no host mounts.

## 8. Migrate, seed, reset

```bash
make prod-migrate                       # alembic upgrade head (one-shot)
make demo-seed                          # SPEC/06_SEED.yaml: synthetic personas and data
curl -X POST http://127.0.0.1:8000/demo/reset   # reset the demo state (DEMO_MODE=1)
```

The seed is explicit, not automatic. A fresh database has schema but no demo users until
`make demo-seed` runs.

## 9. URLs

- App: <http://127.0.0.1:8000>
- Liveness: `/healthz`; readiness: `/readyz`; build identity: `/version`; metrics: `/metrics`
  (internal/loopback).

## 10. Demo accounts

All data is synthetic. Use the demo persona switcher on the login page; no stored passwords
are required in demo mode.

- **Maria Ionescu** — HR specialist, account **disabled** during maternity leave (126
  calendar days). She remains visible in the switcher but cannot sign in; her rights are
  delegated to the director. This is the AC-06 anchor.
- **Andrei Rusu** — director; acts for HR through the active delegation.
- **Cristina Borta** — employee persona for requests, calendar, profile and documents.
- Other personas cover manager, accountant, owner and employees; see the demo panel.

## 11. Verify the flows

1. **Hiring** — requisitions, candidates, CV profile with citations, interview slots, two blind
   scorecards with dissent, offer, and acceptance with the one-time token. The hiring UI is
   being completed in T17; where a screen is not yet available, use the API and the acceptance
   tests as the evidence.
2. **Absences** — annual leave auto-approval and the conflict path with three ranked
   alternatives, sick reporting, policy trace, veto and balance/coverage effects; the manager
   inbox and calendars show the result.
3. **Offboarding** — resignation, notice/last working day, unused-leave compensation, the P09
   checklist, date-X access/token revocation, pending-request cancel/reassign, alumni record.
4. **HR-disabled anchor** — run flows 1–3 while Maria is disabled; the director acts through
   delegation and the audit shows `on_behalf_of_user_id` and `delegation_id`.
5. **Documents and exports** — offer/CIM/ordin/adeverinta DOCX in ru/ro/en with SHA-256,
   dossier ZIP, pontaj/borderou CSV; no PDF in Tier-0.
6. **Audit** — the trace viewer and `/admin/audit/verify` (owner) show the hash chain; no
   mutation path exists through the API.

## 12. Offline run

`OFFLINE=1` is the default: no LLM key, no outbound HTTP, deterministic fallback for the
natural-language intake and CV parsing. Prove it with `/version` (`offline: true`), the UI
offline banner, and no outbound connections from the app container. Do not set an LLM key for
the review.

## 13. Evidence

- CI runs on `main` (lint, type, unit, integration, acceptance, coverage, spec-lint,
  i18n-lint, security, e2e); the PR checks are the per-change evidence.
- Coverage gates: domain branch ≥ 90%, overall ≥ 80%, changed lines ≥ 85%.
- Security: gitleaks, bandit, pip-audit and the CycloneDX SBOM in CI; the `sbom` artifact is
  attached to the workflow run and the release.
- Release assets: `sbom.cdx.json`, `SHA256SUMS`, image digest, compose file and this
  `AGENT_RUN.md`; provenance is the Buildx attestation attached to the image.
- Harness: `make prod-smoke`, `make prod-backup`, `make prod-restore FILE=...` (checksum,
  documents archive, audit chain), and the audit-chain tests.

## 14. Troubleshooting

| Symptom | Check | Action |
|---|---|---|
| `db` unhealthy | `docker compose logs db` | check `.env.prod`, disk, PostgreSQL logs; do not delete volumes |
| migrate exits non-zero | `docker compose logs migrate` | fix the cause, back up, re-run `make prod-migrate` |
| login has no demo user | seed | run `make demo-seed`; a disabled user cannot sign in |
| port 8000 busy | `ss -ltn 'sport = :8000'` | stop the other process/project; the app binds loopback only |
| offline banner | `OFFLINE=1` | expected; deterministic fallback is active |
| digest mismatch | `docker compose config`, `docker image inspect` | use the digest from the release notes; never `latest` |
| documents 403/404 | volume/manifest | check `documents_data` ownership (UID 10001) and the template manifest |

## 15. Stop and cleanup

```bash
make prod-down
docker compose -f compose.prod.yaml --env-file .env.prod down -v   # removes db/documents volumes
```

Preserve logs, the dump and checksums before removing volumes. Do not delete evidence before
the review is complete.

## 16. Security constraints

No secrets in commands, logs, issues or screenshots; the harness is loopback-only; do not
expose port 8000; use synthetic data only; do not test real personal, CV, medical or payroll
data; report vulnerabilities through [`SECURITY.md`](SECURITY.md), never a public issue.

## 17. Known limitations

- Local demo, not production: no TLS, no public demo, no staging beyond the local contract,
  single app process, no horizontal scaling.
- No PDF generation (Tier-1); no real SSO/CNAS/CNAM integration; no e-sign.
- The hiring UI (T17) and the hire Playwright e2e (T14) are still open; the offboarding and
  HR-disabled e2e is merged (T14d). The demo video (T15) is not recorded.
- All 15 agent tools are registered (T11d/T20/T21), including `make_offer` and `accept_offer`.
- OTel/Grafana, log shipping and external telemetry are off/absent by design.

## 18. Support

Use GitHub issues for non-security questions and the private vulnerability reporting channel
for security reports. The maintainer is `@DKovalchuk`. Never send a token or `.env` content.

## 19. Licence

Public source-available repository under **PolyForm Noncommercial 1.0.0** (not OSI open
source); copyright © 2026 Dmitry Kovalchuk. Commercial use, sublicensing or transfer needs
written permission. See [`LICENSE`](LICENSE) and [`LICENSE_STATUS.md`](LICENSE_STATUS.md).

## 20. Provenance

The release notes state the commit, image digest, SBOM hash and `SHA256SUMS`. Verify
`sha256sum -c SHA256SUMS` for the downloaded assets and compare the image digest with
`docker image inspect`. Do not claim a provenance attestation or signature that the release
notes do not list.
