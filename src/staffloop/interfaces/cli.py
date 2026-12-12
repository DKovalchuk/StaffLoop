"""Command-line entry point for local/demo operations."""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:2] == ["outbox", "dispatch"]:
        from staffloop.bootstrap.outbox import run_outbox_dispatch
        from staffloop.bootstrap.settings import get_settings

        report = run_outbox_dispatch(get_settings())
        print(json.dumps(report, sort_keys=True))
        return 0
    print("StaffLoop scaffold. Run: uvicorn staffloop.bootstrap.app:create_app --factory")
    print("Outbox: staffloop outbox dispatch")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
