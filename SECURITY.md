# Security policy

StaffLoop is a public, source-available, local-delivery demo. It processes synthetic HR data
and does not claim production certification. Security reports are still taken seriously.

## 1. Supported versions

| Version | Supported |
|---|---|
| `0.1.x` | yes |
| Older pre-release tags | no |

Only the current `main` and the latest released tag receive fixes.

## 2. Reporting a vulnerability

Do **not** open a public issue, discussion, or pull request for a vulnerability.

Preferred channel: GitHub private vulnerability reporting from the repository's **Security**
tab; private vulnerability reporting is available on the public repository.

If private reporting is not available, contact the maintainer `@DKovalchuk` through GitHub and
ask for a private channel before sharing details. Do not paste secrets, tokens, personal
data, CV content, or medical data into any message.

Include:

- affected version, commit, or image digest;
- the component and route/tool involved;
- reproduction steps with synthetic data;
- impact and a suggested severity;
- whether the issue is already public elsewhere.

Do not include a working exploit against a third party, and do not test against real data.

## 3. Response targets

| Step | Target |
|---|---|
| Acknowledgement | 2 business days |
| Initial triage and severity | 5 business days |
| Critical fix or mitigation | 7 calendar days |
| High | 30 calendar days |
| Medium | 90 calendar days |
| Low | next scheduled release |

These are targets, not a warranty. A fix may be delivered as a patch release, a configuration
change, or a documented mitigation.

## 4. Scope

In scope:

- authentication, sessions, CSRF, and access control;
- RBAC/ABAC, segregation of duties, delegation, and agent-token scopes;
- idempotency, replay, and two-phase agent confirmation;
- injection into SQL, templates, DOCX, CSV, or logs;
- secret leakage in the repository, build, image, or logs;
- path traversal, unsafe file upload, and document storage;
- PII exposure in logs, errors, exports, or the audit trail;
- supply-chain issues in the application image;
- the offline guard and outbound network restrictions.

Out of scope:

- the demo seed data, which is synthetic;
- missing production hardening that is explicitly deferred (TLS, multi-instance, external
  telemetry, real SSO/CNAS integration);
- vulnerabilities in third-party services that are not used by default;
- social engineering and physical attacks;
- denial-of-service testing against a shared host.

## 5. Safe harbour

We will not pursue legal action for good-faith research that:

- stays within the scope above;
- uses synthetic data and a local instance;
- avoids privacy violations, data destruction, and service disruption;
- gives reasonable time to fix before disclosure.

Do not access another person's data, do not pivot to other systems, and do not run automated
scans that degrade the host.

## 6. Disclosure

- We prefer coordinated disclosure after a fix is available.
- We will credit the reporter unless anonymity is requested.
- We do not run a paid bug bounty.
- A public advisory is published only after the fix and with the maintainer's approval.

## 7. Security controls in the repository

- `gitleaks` in CI with the repository-specific `.gitleaks.toml`; pre-commit runs the
  `detect-private-key` hook. No secret scanning is assumed from the GitHub plan.
- `bandit`, `pip-audit` and a CycloneDX SBOM in CI. `semgrep` and image scanning with `trivy`
  are not wired in Tier-0; they are recorded as release-hardening follow-ups rather than
  claimed as active controls.
- Dependabot alerts and security updates for `uv`, GitHub Actions, and Docker.
- Pinned GitHub Actions by commit SHA; minimal `permissions`; no `pull_request_target`.
- Private GHCR images; reviewer access through a short-lived fine-grained PAT with
  `read:packages`.
- Server-side authorization on every route and agent tool; CSRF on browser mutations.
- Parameterized SQL; escaped templates; validated uploads; immutable documents with SHA-256.
- Structured logs with no PII, no request bodies, and `LOG_LLM=0`.
- An append-only, hash-chained audit log with an admin verification endpoint.
- Offline-first default with no outbound call except the explicitly configured LLM provider.

## 8. Secrets and incidents

A secret that reaches the repository is treated as compromised:

1. Revoke or rotate it immediately.
2. Remove it from the working tree and add a regression check.
3. Record the incident in the private project log; do not rewrite public history as the only
   response.
4. If the secret was a GitHub token or package token, revoke the token and review access.

## 9. Privacy

- The repository, seed, tests, and demo use synthetic data only.
- No real CVs, identity documents, medical certificates, or payroll data are committed.
- The application does not send telemetry. OTel is Tier-1 and off by default.
- The audit trail stores references and hashes for sensitive content, not the content itself.

## 10. Licence and ownership

The repository is public and source-available under the PolyForm Noncommercial 1.0.0 licence.
Nothing in this policy grants a commercial-use or redistribution right beyond `LICENSE`
to redistribute the code, the demo, or the document templates.
