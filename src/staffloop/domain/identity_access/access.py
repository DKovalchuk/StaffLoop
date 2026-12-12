"""Agent-scope mapping for the principal profile.

T03a exposes the capability bundles returned by ``GET /me``. The permission catalogue,
ABAC scopes, SoD, and routing are added by the RBAC slice.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

_ROLE_AGENT_SCOPES: Mapping[str, frozenset[str]] = {
    "employee": frozenset({"employee"}),
    "manager": frozenset({"employee", "manager"}),
    "director": frozenset({"employee", "manager", "director"}),
    "hr": frozenset({"employee", "hr"}),
    "accountant": frozenset({"employee", "accountant"}),
    "owner": frozenset({"director"}),
}


def agent_scopes_for_roles(role_codes: Iterable[str]) -> set[str]:
    """Map role codes to the agent capability bundles returned by ``GET /me``."""
    scopes: set[str] = set()
    for role_code in role_codes:
        scopes |= _ROLE_AGENT_SCOPES.get(role_code, frozenset())
    return scopes
