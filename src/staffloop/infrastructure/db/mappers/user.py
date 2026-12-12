"""Explicit mappers for the User aggregate and server-side sessions."""

from __future__ import annotations

from typing import Any

from staffloop.domain.identity_access.credential import LocalCredential
from staffloop.domain.identity_access.session import UserSession
from staffloop.domain.identity_access.user import AuthIdentity, User, UserStatus


def identity_to_domain(row: Any) -> AuthIdentity:
    return AuthIdentity(
        id=row.id,
        organization_id=row.organization_id,
        user_id=row.user_id,
        provider=row.provider,
        issuer=row.issuer,
        subject=row.subject,
        email_at_provider=row.email_at_provider,
        email_verified=row.email_verified,
        created_at=row.created_at,
        last_used_at=row.last_used_at,
    )


def identity_to_row(identity: AuthIdentity) -> dict[str, Any]:
    return {
        "id": identity.id,
        "organization_id": identity.organization_id,
        "user_id": identity.user_id,
        "provider": identity.provider,
        "issuer": identity.issuer,
        "subject": identity.subject,
        "email_at_provider": identity.email_at_provider,
        "email_verified": identity.email_verified,
        "created_at": identity.created_at,
        "last_used_at": identity.last_used_at,
    }


def credential_to_domain(row: Any) -> LocalCredential:
    return LocalCredential(
        user_id=row.user_id,
        password_hash=row.password_hash,
        password_algo=row.password_algo,
        password_updated_at=row.password_updated_at,
        must_change=row.must_change,
        failed_attempts=row.failed_attempts,
        locked_until=row.locked_until,
    )


def credential_to_row(credential: LocalCredential) -> dict[str, Any]:
    return {
        "user_id": credential.user_id,
        "password_hash": credential.password_hash,
        "password_algo": credential.password_algo,
        "password_updated_at": credential.password_updated_at,
        "must_change": credential.must_change,
        "failed_attempts": credential.failed_attempts,
        "locked_until": credential.locked_until,
    }


def user_to_domain(
    user_row: Any,
    identity_rows: list[Any],
    credential_row: Any | None,
) -> User:
    return User.reconstitute(
        id=user_row.id,
        version=user_row.version,
        organization_id=user_row.organization_id,
        person_id=user_row.person_id,
        status=UserStatus(user_row.status),
        preferred_locale=user_row.preferred_locale,
        is_demo=user_row.is_demo,
        last_login_at=user_row.last_login_at,
        deactivated_at=user_row.deactivated_at,
        deactivation_reason=user_row.deactivation_reason,
        identities=tuple(identity_to_domain(row) for row in identity_rows),
        credential=credential_to_domain(credential_row) if credential_row is not None else None,
    )


def user_to_row(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "organization_id": user.organization_id,
        "person_id": user.person_id,
        "status": user.status.value,
        "preferred_locale": user.preferred_locale,
        "is_demo": user.is_demo,
        "last_login_at": user.last_login_at,
        "deactivated_at": user.deactivated_at,
        "deactivation_reason": user.deactivation_reason,
        "version": user.version,
    }


def session_to_domain(row: Any) -> UserSession:
    return UserSession(
        id=row.id,
        user_id=row.user_id,
        token_hash=row.token_hash,
        csrf_hash=row.csrf_hash,
        created_at=row.created_at,
        last_seen_at=row.last_seen_at,
        idle_expires_at=row.idle_expires_at,
        absolute_expires_at=row.absolute_expires_at,
        revoked_at=row.revoked_at,
        ip_address=str(row.ip_address) if row.ip_address is not None else None,
        user_agent=row.user_agent,
    )


def session_to_row(session: UserSession) -> dict[str, Any]:
    return {
        "id": session.id,
        "user_id": session.user_id,
        "token_hash": session.token_hash,
        "csrf_hash": session.csrf_hash,
        "created_at": session.created_at,
        "last_seen_at": session.last_seen_at or session.created_at,
        "idle_expires_at": session.idle_expires_at,
        "absolute_expires_at": session.absolute_expires_at,
        "revoked_at": session.revoked_at,
        "ip_address": session.ip_address,
        "user_agent": session.user_agent,
    }
