"""Expose process-local lifecycle state to the health endpoint."""

from __future__ import annotations

from typing import Protocol


class ActivityTracker(Protocol):
    @property
    def active_requests(self) -> int: ...

    def idle_remaining_seconds(self) -> int: ...


_tracker: ActivityTracker | None = None


def configure_managed_state(tracker: ActivityTracker | None) -> None:
    global _tracker
    _tracker = tracker


def get_managed_state() -> dict[str, object]:
    if _tracker is None:
        return {"managed": False, "active_requests": 0, "idle_remaining_seconds": None}
    return {
        "managed": True,
        "active_requests": _tracker.active_requests,
        "idle_remaining_seconds": _tracker.idle_remaining_seconds(),
    }
