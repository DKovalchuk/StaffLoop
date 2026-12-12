"""Identity & access bounded context: accounts, identities, credentials, sessions."""

from staffloop.domain.identity_access.access import agent_scopes_for_roles
from staffloop.domain.identity_access.credential import LocalCredential
from staffloop.domain.identity_access.session import UserSession
from staffloop.domain.identity_access.user import AuthIdentity, User, UserStatus

__all__ = [
    "AuthIdentity",
    "LocalCredential",
    "User",
    "UserSession",
    "UserStatus",
    "agent_scopes_for_roles",
]
