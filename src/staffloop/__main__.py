"""Process entry point for `python -m staffloop`."""

from __future__ import annotations

import uvicorn


def main() -> None:
    # Bind all interfaces for the compose/container runtime (see Dockerfile).
    uvicorn.run(
        "staffloop.bootstrap.app:create_app",
        factory=True,
        host="0.0.0.0",
        port=8000,
    )


if __name__ == "__main__":
    main()
