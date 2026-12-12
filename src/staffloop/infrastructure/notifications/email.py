"""Stubbed e-mail sender: no network call, ever (offline-first demo)."""

from __future__ import annotations


class StubEmailSender:
    """A deterministic no-op transport; the notification row records delivery state."""

    def __init__(self) -> None:
        self.sent: list[object] = []

    def send(self, notification: object) -> None:
        self.sent.append(notification)
