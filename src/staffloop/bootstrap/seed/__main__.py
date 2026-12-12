"""``python -m staffloop.bootstrap.seed`` — load or reset the synthetic demo dataset."""

from __future__ import annotations

import argparse
import json
import sys

from staffloop.bootstrap.seed.runner import demo_reset, ensure_demo_reset_allowed, seed_all
from staffloop.bootstrap.settings import get_settings
from staffloop.infrastructure.db import build_engine


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load the StaffLoop synthetic demo dataset.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="truncate every migrated table and reload the seed (demo mode only)",
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    if args.reset:
        ensure_demo_reset_allowed(settings)

    engine = build_engine(settings.database_url)
    try:
        report = demo_reset(engine, allowed=True) if args.reset else seed_all(engine)
    finally:
        engine.dispose()

    print(
        json.dumps(
            {"reset": args.reset, "seed": report.as_dict()},
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
