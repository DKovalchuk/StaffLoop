"""Pure domain helpers shared by bounded contexts."""

from __future__ import annotations

from uuid import UUID, uuid4


def new_id() -> UUID:
    """Create a new entity identifier."""
    return uuid4()


def parse_id(value: str) -> UUID:
    """Parse a UUID string; raises ValueError for a malformed value."""
    return UUID(value)


def is_uuid(value: str) -> bool:
    """Return True when the string is a valid UUID."""
    try:
        UUID(value)
    except (ValueError, AttributeError, TypeError):
        return False
    return True
