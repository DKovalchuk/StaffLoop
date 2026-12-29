# ADR-0018: Time-boxed Azure Container Apps demo and public GHCR image

- **Status:** Accepted (owner request 2026-12-15); amended 2026-12-29 — the hosted demo
  was deleted and the cost guard removed
- **Date:** 2026-12-15
- **Deciders:** product owner, project lead
- **Related:** `SPEC/09_TASKS.yaml` T26, `SPEC/19_DELIVERY_SECURITY.md`,
  `docs/engineering/CI_CD.md`, `docs/runbook.md`, `docs/DECISIONS.md` D-58,
  ADR-0015, ADR-0017

## Context

The owner asked for a low-cost, time-boxed Azure demo: scale to zero when idle,
ephemeral disks and an ephemeral PostgreSQL, a waiting page while containers start,
manual CD from GitHub, and a hard budget target of $2. The existing contract
(`SPEC/19_DELIVERY_SECURITY.md`, D-12) explicitly excluded a public hosted demo and
private GHCR meant a deployment would need a registry token or ACR.

The repository is already public under ADR-0017. The application image contains the
same source, templates, config, and static assets, and no secrets, `.env` values, or
real personal data. A public image therefore does not disclose anything that is not
already in the public source tree.

## Decision

1. The Azure demo is a **time-boxed, synthetic-data, public demo** on Azure Container
   Apps Consumption. It is not a production service and carries no SLA claim.
2. One Container App holds the application and a PostgreSQL 16 sidecar. Both have
   0.5 vCPU / 1 GiB, the app has external HTTPS ingress on port 8000, and the app
   scales between 0 and 1 replicas. Both containers share the replica lifecycle;
   their disks and database are ephemeral.
3. On every cold start the application process first serves a small status API, waits
   for the sidecar, runs Alembic and the idempotent demo seed, then hands port 8000 to
   the normal uvicorn application. A successful scale-in loses all demo data; the
   next wake restores the seed.
4. An always-available static waiting page is hosted on an Azure Storage static
   website (no compute). It polls the app status endpoints and redirects when the
   application is ready. The app's default Container Apps FQDN and the storage
   endpoint remain stable while the environment/resource group exists.
5. The GHCR package is **public** for this demo and remains public while the image
   contains only public source/config and no secrets. The build, digest promotion,
   and SBOM/provenance contract in ADR-0015 is unchanged.
6. CD is manual only: a `workflow_dispatch` workflow deploys a digest-pinned image or
   deletes the resource group. A merge to `main` does not deploy or release. Releases
   remain manual (tag or `workflow_dispatch`), and the project lead owns tag/GitHub
   Release actions.
7. The demo has a resource-group budget of $2/month with alerts. The intended lifetime
   is 4–5 days, followed by the manual `destroy` operation. The scheduled/manual
   cost-guard workflow and its script were removed on 2026-12-29 after the hosted demo
   was deleted; the budget alert remains the only cost signal.
8. No Log Analytics workspace, VNet, ACR, or other always-on compute is added.
   Telemetry remains off and all demo data is synthetic.

## Consequences

- Reviewers can open the public waiting page and the public app URL directly; the
  app URL wakes the revision and the page shows the observable startup stage.
- The demo cannot keep state across an idle scale-in; documents and database rows
  are restored from the seed on the next request.
- The public image no longer needs a read:packages token for this environment. A
  future private deployment would need ACR or a registry credential and a new
  decision.
- `SPEC/19` keeps the local harness as the production-like delivery contract and
  records the Azure demo as an explicit, temporary exception. The no-public-demo
  rule still applies everywhere else.
- The default Container Apps FQDN is stable for the life of the environment; a
  custom domain is out of scope for the minimum demo.
- Logs are not retained centrally; diagnostics use the local container logs and
  health endpoints. This is acceptable for a 4–5 day synthetic demo.

## Alternatives considered

- **Managed Azure Database for PostgreSQL:** rejected for the minimum demo because it
  cannot scale to zero and adds persistent cost; an ephemeral sidecar matches the
  requested cost target.
- **Separate DB Container App with TCP scale-to-zero:** rejected; a multi-container
  app makes both containers share a replica lifecycle and removes cross-app cold
  start ordering and TCP wake-up risk.
- **Azure Container Registry:** rejected for the minimum demo; its fixed monthly fee
  would consume a large share of the $2 budget.
- **GitHub Pages for the waiting page:** viable and free, but the owner asked to keep
  the demo on Azure; Blob Storage static website costs cents and stays in the same
  resource group.
- **Always-on waiting page container:** rejected; it would defeat scale-to-zero and
  consume the budget while nobody uses the demo.
- **Automatic deploy/release on merge:** rejected; deployments and releases are
  deliberate manual actions, consistent with the owner's request.
