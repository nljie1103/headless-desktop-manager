from __future__ import annotations

import importlib.machinery
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "privileged" / "hdm-web-updater"
LOADER = importlib.machinery.SourceFileLoader("hdm_web_updater_helper", str(SCRIPT))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
updater = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(updater)


class UpdaterServiceRestartTests(unittest.TestCase):
    def test_schedules_delayed_restart_only_when_managed_service_exists(self):
        result = type("Result", (), {"returncode": 0})()
        with patch.object(Path, "is_file", return_value=True), patch.object(
            updater.subprocess, "run", return_value=result
        ) as run:
            self.assertTrue(updater.schedule_web_service_restart())
        argv = run.call_args.args[0]
        self.assertEqual(argv[:4], [
            "/usr/bin/systemd-run", "--quiet", "--on-active=5s",
            "/usr/local/sbin/hdm-web-updater",
        ])
        self.assertEqual(argv[4:], ["activate-web"])

    def test_scheduled_is_not_success_and_times_out(self):
        with patch.object(Path, "resolve", return_value=Path("/opt/hdm/releases/v1")):
            state = updater.scheduled({"updated_at": int(updater.time.time())})
        self.assertEqual(state["status"], "running")
        self.assertTrue(updater.pending(state))
        state["updated_at"] -= 130
        self.assertFalse(updater.pending(state))

    def test_does_not_schedule_restart_without_managed_service(self):
        with patch.object(Path, "is_file", return_value=False), patch.object(
            updater.subprocess, "run"
        ) as run:
            self.assertFalse(updater.schedule_web_service_restart())
        run.assert_not_called()

    def test_reports_failure_if_restart_cannot_be_scheduled(self):
        result = type("Result", (), {"returncode": 1})()
        with patch.object(Path, "is_file", return_value=True), patch.object(
            updater.subprocess, "run", return_value=result
        ):
            with self.assertRaisesRegex(RuntimeError, "restart"):
                updater.schedule_web_service_restart()


if __name__ == "__main__":
    unittest.main()
