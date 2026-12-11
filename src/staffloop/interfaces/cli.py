"""Command-line entry point for local/demo operations."""

from __future__ import annotations


def main() -> int:
    print("StaffLoop scaffold. Run: uvicorn staffloop.bootstrap.app:create_app --factory")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
