"""Canonical hashing for the agent-tool protocol (SPEC/12 preview_hash)."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json(value: Any) -> str:
    """Deterministic JSON used for argument and preview hashes."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=str,
    )


def sha256_hex(value: Any) -> str:
    """SHA-256 over the canonical form, lowercase hex (no prefix)."""
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def preview_digest(
    *,
    preview: Any,
    policy_version: int | None = None,
    facts_hash: str | None = None,
) -> str:
    """Hex digest of the preview, policy version and facts hash."""
    return sha256_hex(
        {"preview": preview, "policy_version": policy_version, "facts_hash": facts_hash}
    )


def prefixed(digest: str) -> str:
    """The wire form of a preview hash."""
    return f"sha256:{digest}"
