"""YAML policy catalogue loader (adapter).

The domain owns validation and composition; this adapter only reads files. The v2 fixture
declares ``inherits: leave_approval_v1.yaml`` so the executable catalogue has one source of
truth and a disable/retune override cannot drift from the v1 conditions.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import yaml

from staffloop.domain.policy.catalogue import validate_catalogue
from staffloop.domain.policy.config import merge_policy_config
from staffloop.domain.policy.document import PolicyDocument, parse_policy_config
from staffloop.domain.policy.errors import PolicyValidationError


def default_policy_dir() -> Path:
    """Repository ``config/policies`` directory."""
    return Path(__file__).resolve().parents[4] / "config" / "policies"


def load_policy_documents(directory: Path | None = None) -> tuple[PolicyDocument, ...]:
    """Load, compose and validate every policy YAML file in ``directory``."""
    root = directory or default_policy_dir()
    raw_by_name: dict[str, Mapping[str, object]] = {}
    for path in sorted(root.glob("*.yaml")):
        raw_by_name[path.name] = _read_mapping(path)
    documents = [parse_policy_config(_resolve(name, raw_by_name, ())) for name in raw_by_name]
    validate_catalogue(documents)
    return tuple(sorted(documents, key=lambda document: (document.policy_id, document.version)))


def _read_mapping(path: Path) -> Mapping[str, object]:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise PolicyValidationError(
            "policy.config.unreadable", details={"file": str(path)}
        ) from error
    except yaml.YAMLError as error:
        raise PolicyValidationError(
            "policy.config.invalid_yaml", details={"file": str(path)}
        ) from error
    if not isinstance(raw, Mapping):
        raise PolicyValidationError("policy.config.invalid_shape", details={"file": str(path)})
    return raw


def _resolve(
    name: str,
    raw_by_name: Mapping[str, Mapping[str, object]],
    chain: tuple[str, ...],
) -> Mapping[str, object]:
    if name in chain:
        raise PolicyValidationError(
            "policy.config.inheritance_cycle",
            details={"chain": [*chain, name]},
        )
    raw = raw_by_name.get(name)
    if raw is None:
        raise PolicyValidationError(
            "policy.config.missing_base", details={"file": name, "chain": list(chain)}
        )
    base_name = raw.get("inherits")
    if base_name is None:
        return raw
    if not isinstance(base_name, str):
        raise PolicyValidationError("policy.config.invalid_inherits", details={"file": name})
    base = _resolve(base_name, raw_by_name, (*chain, name))
    override = {key: value for key, value in raw.items() if key != "inherits"}
    return merge_policy_config(base, override)
