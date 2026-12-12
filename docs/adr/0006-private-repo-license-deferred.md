# ADR-0006: Private repository, license deferred

- **Status:** Superseded by ADR-0017 (2026-12-12)
- **Date:** 2026-12-11
- **Deciders:** project lead
- **Supersedes:** earlier working assumption of a public GitHub repo under PolyForm
  Noncommercial

## Context

The task was initially discussed as a public portfolio piece under a non-commercial license.
The client has not confirmed who owns the test code or whether it may be published. Publishing
or licensing before ownership is known creates legal and professional risk.

## Decision

Keep the repository private on GitHub. Do not add a public license file yet. Record the status
in `docs/legal/IP.md` as ownership TBD. Do not call the project open source. Provide the reviewer
with a read-only collaborator account plus a fine-grained PAT (contents read, packages read,
metadata read; 7-day expiry; revoke after review), and document the access in `AGENT_RUN.md`.
Fallback: a GitHub Release bundle with source archive, image tarball, and checksums.

## Consequences

- No public claims; README must state “private, license pending”.
- Private GHCR images require reviewer authentication; the token covers `read:packages`.
- GitHub Free/Pro private repos do not get CodeQL/secret scanning; CI uses OSS tools.
- The public/private and license decision becomes a follow-up after the client answers.
- The earlier PolyForm Noncommercial plan is explicitly superseded.

## Alternatives considered

- **Public repo + PolyForm NC:** deferred until ownership is known.
- **BUSL/Proprietary now:** premature; licensing needs an owner.
- **Archive only:** rejected; the reviewer benefits from the repo history and CI.

## References

- `docs/legal/IP.md`, `SPEC/19_DELIVERY_SECURITY.md`, `AGENT_RUN.md` (Phase 1)
