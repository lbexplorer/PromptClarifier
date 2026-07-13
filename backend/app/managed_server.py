"""Run the local extension backend as a single idle-aware Uvicorn process."""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

import uvicorn

from app.main import app
from app.managed_state import configure_managed_state


class IdleActivityTracker:
    """Track active HTTP requests and the last completed activity time."""

    def __init__(self, idle_seconds: float) -> None:
        self.idle_seconds = idle_seconds
        self._last_activity = time.monotonic()
        self._active_requests = 0
        self._lock = threading.Lock()

    def begin_request(self) -> None:
        with self._lock:
            self._active_requests += 1
            self._last_activity = time.monotonic()

    def end_request(self) -> None:
        with self._lock:
            self._active_requests = max(0, self._active_requests - 1)
            self._last_activity = time.monotonic()

    def should_exit(self) -> bool:
        with self._lock:
            return self._active_requests == 0 and time.monotonic() - self._last_activity >= self.idle_seconds

    @property
    def active_requests(self) -> int:
        with self._lock:
            return self._active_requests

    def touch(self) -> None:
        with self._lock:
            self._last_activity = time.monotonic()

    def idle_remaining_seconds(self) -> int:
        with self._lock:
            remaining = self.idle_seconds - (time.monotonic() - self._last_activity)
            return max(0, int(remaining))


class ManagedActivityMiddleware:
    """Keep long-running requests active so they are never interrupted by idle exit."""

    def __init__(self, application: Callable[..., Awaitable[None]], tracker: IdleActivityTracker) -> None:
        self.application = application
        self.tracker = tracker

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        if scope.get("type") != "http":
            await self.application(scope, receive, send)
            return

        if scope.get("path") == "/health":
            self.tracker.touch()
            await self.application(scope, receive, send)
            return

        self.tracker.begin_request()
        try:
            await self.application(scope, receive, send)
        finally:
            self.tracker.end_request()


def write_pid_file(pid_file: Path) -> None:
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "pid": os.getpid(),
        "started_at_unix": time.time(),
        "python_executable": str(Path(sys.executable).resolve()),
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    temporary_file = pid_file.with_suffix(pid_file.suffix + ".tmp")
    temporary_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    temporary_file.replace(pid_file)


def remove_owned_pid_file(pid_file: Path) -> None:
    try:
        payload = json.loads(pid_file.read_text(encoding="utf-8"))
        if payload.get("pid") == os.getpid():
            pid_file.unlink(missing_ok=True)
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        # A stale or externally modified file must not break server shutdown.
        return


def run_managed_server(host: str, port: int, idle_seconds: float, pid_file: Path) -> None:
    tracker = IdleActivityTracker(idle_seconds)
    configure_managed_state(tracker)
    managed_app = ManagedActivityMiddleware(app, tracker)
    config = uvicorn.Config(managed_app, host=host, port=port, reload=False, access_log=False)
    server = uvicorn.Server(config)
    monitor_stop = threading.Event()
    stop_file = pid_file.with_suffix(pid_file.suffix + ".stop")
    stop_file.unlink(missing_ok=True)

    def monitor_idle() -> None:
        while not monitor_stop.wait(1.0):
            if stop_file.exists() or tracker.should_exit():
                server.should_exit = True
                return

    write_pid_file(pid_file)
    monitor = threading.Thread(target=monitor_idle, name="promptclarifier-idle-monitor", daemon=True)
    monitor.start()
    try:
        server.run()
    finally:
        monitor_stop.set()
        configure_managed_state(None)
        stop_file.unlink(missing_ok=True)
        remove_owned_pid_file(pid_file)
        (pid_file.parent / "backend-start.lock").unlink(missing_ok=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="PromptClarifier managed local backend")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--idle-seconds", type=float, default=1200)
    parser.add_argument("--pid-file", type=Path, required=True)
    args = parser.parse_args()
    if args.idle_seconds < 60:
        parser.error("--idle-seconds must be at least 60")
    return args


if __name__ == "__main__":
    arguments = parse_args()
    run_managed_server(arguments.host, arguments.port, arguments.idle_seconds, arguments.pid_file)
