# Security and authentication playbook

Normative: `SPEC/13_RBAC_MATRIX.md`, `SPEC/08_NFR.yaml`, ADR-0011, ADR-0012,
[`RELIABILITY.md`](../../engineering/RELIABILITY.md).

## Authentication

- Session cookie: random 256-bit token, `HttpOnly`, `SameSite=Lax`, `Secure` on HTTPS;
  database stores only the SHA-256 hash; rotate on login; revoke on logout and disable.
- Local passwords: Argon2id, per-password salt embedded in the PHC string, rehash on login when
  parameters change. Never log the password, the hash, or the pepper.
- Unknown user and wrong password return the same response and take comparable time.
- Rate limit `/auth/login`; lockout with `failed_attempts`/`locked_until`.
- External identities: OIDC first, SAML via broker, LDAP last. Never store corporate passwords.
  Link by verified email only with an explicit invitation/admin decision.
- Demo role switcher only when `DEMO_MODE=1`; disabled users cannot be selected.

## Authorization

- Server-side on every route and tool; UI hiding is not a control.
- Resolve permissions: roles → permissions → delegation → token scopes → ABAC scope → SoD.
- Deny by default; out-of-scope resource returns 404, insufficient action on a known resource
  returns 403.
- Every denial path has a test (role × action × scope).
- SoD in a domain service, never in a trigger or CHECK.
- Agent tokens: hashed, scoped, expiring, revocable; two-phase mutations with idempotency key.

## Data protection

- No PII, CV text, medical details, document content, or secrets in logs, metrics, fixtures,
  or PR text.
- Medical details are restricted; diagnosis is never stored.
- SQL is parameterized; templates escape; uploads validated and stored outside the web root.
- `OFFLINE=1` makes no outbound call; external HTTP is allowlisted, timed out, retried only for
  transient errors, circuit-broken.

## Checks

```bash
uv run bandit -q -c pyproject.toml -r src
uv run pip-audit
gitleaks detect --no-banner
uv run pytest -m "unit or integration" -q
```

## Common mistakes

- A role check in the template only.
- A permission check that trusts a client-supplied `employee_id`.
- Storing the raw session token or password in the database.
- Returning different errors for unknown user vs wrong password.
- Logging a request body with an email or a document number.
- Adding an index or a new table without owner/PII review.
