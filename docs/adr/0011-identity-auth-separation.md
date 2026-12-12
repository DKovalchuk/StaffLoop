# ADR-0011: Separate person contact, account, and authentication identities

- **Status:** Accepted (owner approved 2026-12-12)
- **Date:** 2026-12-12
- **Deciders:** product owner, project lead
- **Owner decision:** schema and port only; the demo uses email + password, SSO is Tier-1.
- **Related:** `docs/architecture/DATA_MODEL_REVIEW.md` §1; `SPEC/11_DATA_MODEL.sql`

## Context

The initial schema stored the same email on `people` and `users`, stored `password_hash` and a
single `role` on `users`, and had no place for an external identity provider. That couples the
person's contact data to the login identifier, makes email changes dangerous, and blocks
corporate OIDC/SAML/LDAP authentication without a redesign. It also puts secrets in a table
that is read for profiles and lists.

## Decision

1. **`people`** owns personal/contact data. `email` becomes nullable and unique per
   organisation only when present (`UNIQUE (organization_id, lower(email)) WHERE email IS NOT
   NULL`).
2. **`users`** is the account anchor: `person_id`, `status`, `preferred_locale`, `is_demo`,
   `last_login_at`, `deactivated_at/reason`, `version`. It stores no email, password, or role.
3. **`auth_identities`** stores `(organization_id, user_id, provider, issuer, subject,
   email_at_provider, email_verified)`. `subject` is the stable provider identifier. Unique
   `(provider, issuer, subject)`; unique `(user_id, provider, issuer)`. For the `local`
   provider, `email_at_provider` is the login handle, so it has a partial unique index
   `(organization_id, lower(email_at_provider)) WHERE provider = 'local'`. For OIDC/SAML/LDAP
   the email is an attribute, not a key.
4. **`local_credentials`** stores the local password hash (PHC string with embedded salt),
   algorithm, update time, failed attempts, and lockout. One row per user, only for local auth.
5. **`user_sessions`** stores a SHA-256 hash of the session token, CSRF hash, idle/absolute
   expiry, and revocation. Cookies carry the random token, never the hash.
6. **Corporate authentication** is an adapter behind the `IdentityProvider` port. Priority:
   OIDC, then SAML through a broker, then LDAP bind. Corporate passwords are never stored or
   logged. Just-in-time provisioning is off by default; linking to an existing person requires
   verified email and an explicit decision.
7. Tier-0 keeps the demo role switcher. SSO is schema-ready but not implemented; it would be a
   Tier-1 scope change.

## Consequences

- Email change no longer breaks the login; a person can have several identities.
- The password hash is isolated; profile queries cannot accidentally select it.
- Session revocation becomes immediate and server-side.
- T03 must seed `local_credentials` only in tests, never in the demo seed.
- Migration `0002` backfills existing users into a local identity, then drops the old columns.
- One extra join is needed to resolve the login email; the identity lookup is indexed by
  `(provider, issuer, subject)`.

## Alternatives considered

- **Keep one `users.email` and add SSO later:** rejected; the login identifier and contact would
  remain conflated, and account linking would be a breaking migration.
- **A separate password table with separate salt column:** rejected; Argon2 PHC already embeds
  the per-password salt, and two columns can diverge.
- **Store corporate passwords for LDAP fallback:** rejected; violates least privilege and the
  no-secrets rule.
- **JIT-provision any verified email:** rejected; account takeover risk without an invitation
  or admin approval.
