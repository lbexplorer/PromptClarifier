import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.managed_server import IdleActivityTracker, remove_owned_pid_file, write_pid_file
from app.managed_state import configure_managed_state, get_managed_state
from app.main import health_check


class ManagedServerTest(unittest.TestCase):
    def tearDown(self):
        configure_managed_state(None)

    def test_active_request_prevents_idle_exit(self):
        with patch("app.managed_server.time.monotonic", return_value=0):
            tracker = IdleActivityTracker(idle_seconds=20)
            tracker.begin_request()

        with patch("app.managed_server.time.monotonic", return_value=120):
            self.assertFalse(tracker.should_exit())
            tracker.end_request()

        with patch("app.managed_server.time.monotonic", return_value=139):
            self.assertFalse(tracker.should_exit())
        with patch("app.managed_server.time.monotonic", return_value=140):
            self.assertTrue(tracker.should_exit())

    def test_pid_file_is_removed_only_by_its_owner(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as temp_dir:
            pid_file = Path(temp_dir) / "managed-backend.json"
            write_pid_file(pid_file)
            metadata = json.loads(pid_file.read_text(encoding="utf-8"))
            self.assertEqual(metadata["pid"], os.getpid())
            self.assertTrue(metadata["python_executable"])

            metadata["pid"] = os.getpid() + 1
            pid_file.write_text(json.dumps(metadata), encoding="utf-8")
            remove_owned_pid_file(pid_file)
            self.assertTrue(pid_file.exists())

            metadata["pid"] = os.getpid()
            pid_file.write_text(json.dumps(metadata), encoding="utf-8")
            remove_owned_pid_file(pid_file)
            self.assertFalse(pid_file.exists())

    def test_health_identifies_service_and_exposes_managed_activity(self):
        tracker = IdleActivityTracker(idle_seconds=1200)
        configure_managed_state(tracker)
        tracker.begin_request()

        response = health_check()

        self.assertEqual(response["status"], "ok")
        self.assertEqual(response["service"], "promptclarifier")
        self.assertTrue(response["managed"])
        self.assertEqual(response["active_requests"], 1)
        self.assertGreater(response["idle_remaining_seconds"], 0)

        tracker.end_request()
        configure_managed_state(None)
        self.assertFalse(get_managed_state()["managed"])


if __name__ == "__main__":
    unittest.main()
