# ADR-0017: Public repository under PolyForm Noncommercial 1.0.0

- **Status:** Accepted
- **Date:** 2026-12-12
- **Deciders:** project owner (copyright holder), project lead
- **Supersedes:** ADR-0006 (private repository, license deferred)
- **Related:** `docs/legal/IP.md`, `LICENSE`, `LICENSE_STATUS.md`, `SPEC/19_DELIVERY_SECURITY.md`,
  `docs/DECISIONS.md` D-17, Q-02

## Context

The engagement was unpaid; no payment or copyright assignment was made. The owner retains all
rights to the code, specifications, documentation, templates, and demo assets. Ownership is no
longer unknown, so the Phase 0 default (private repository, license deferred) no longer applies.

The earlier Phase 0 plan considered a public repository under a noncommercial license and was
deferred only until ownership was known (ADR-0006). The owner now chooses to publish the
repository while keeping commercial reuse under control.

## Decision

1. The repository becomes **public** on GitHub (`DKovalchuk/StaffLoop`).
2. The source, specifications, documentation, templates, and demo assets are licensed under the
   **PolyForm Noncommercial License 1.0.0** with the required notice
   `Copyright (c) 2026 Dmitry Kovalchuk`.
3. PolyForm Noncommercial is **source-available, not OSI open source**. README and package
   metadata must not call the project open source.
4. Copyright remains with the owner. No ownership assignment or transfer is made. Commercial
   use, sublicensing, or transfer requires a separate written permission.
5. Private GHCR images remain private; source visibility and image-package visibility are
   separate. A `read:packages` token is still needed to pull private images.
6. Third-party dependencies and assets remain under their own licenses; `uv.lock` and the SBOM
   are the component inventory.
7. The repository history is scanned for secrets before the visibility change; no real personal
   data or client-confidential content is added.

## Consequences

- Reviewers and the public can read the source without a collaborator invite or PAT.
- Commercial reuse of the code is not granted by the public repository; a company must request
  permission.
- The project cannot be described as open source or submitted to an open-source directory.
- Branch protection and GitHub secret scanning/CodeQL become available on the public plan; the
  CI hardening task T14 can adopt them. The existing OSS scans remain in force.
- The client-context references in `SPEC/01`, `SPEC/03`, and `docs/legal/sources.md` are public
  company information; the owner confirms they may remain, or they are sanitized before the
  visibility change.

## Alternatives considered

- **MIT/Apache-2.0:** rejected; they grant broad commercial reuse and do not match the owner's
  intent to keep commercial rights.
- **AGPL-3.0:** rejected; it is a strong copyleft open-source license and permits commercial use
  with source obligations, which is not the desired posture.
- **All rights reserved (no license):** rejected; a public repository without a license is
  read-only in practice and does not state the noncommercial permission clearly.
- **BUSL-1.1:** rejected; time-limited non-compete complexity is unnecessary for a portfolio
  demo.

## References

- [PolyForm Noncommercial 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0)
- SPDX: `PolyForm-Noncommercial-1.0.0`
