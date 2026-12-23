from __future__ import annotations

import subprocess
import unittest
from unittest.mock import patch

from hdm_web import system_actions


class SystemActionAdapterTests(unittest.TestCase):
    def test_plan_uses_fixed_sudo_helper_and_validated_package(self):
        payload = {"action": "install", "package": "firefox", "already_installed": False, "plan_hash": "a" * 64}
        result = subprocess.CompletedProcess([], 0, '{"action":"install","package":"firefox","already_installed":false,"plan_hash":"' + 'a' * 64 + '"}', "")
        with patch.object(system_actions.subprocess, "run", return_value=result) as run:
            self.assertEqual(system_actions.plan("install", "firefox"), payload)
        argv = run.call_args.args[0]
        self.assertEqual(argv, ["/usr/bin/sudo", "-n", "/usr/local/sbin/hdm-web-system", "plan-install", "firefox"])
        self.assertFalse(run.call_args.kwargs["shell"])

    def test_invalid_package_never_reaches_sudo(self):
        with patch.object(system_actions.subprocess, "run") as run:
            with self.assertRaises(system_actions.SystemActionError):
                system_actions.plan("install", "firefox;id")
        run.assert_not_called()

    def test_start_requires_plan_fingerprint_and_passes_it_to_fixed_helper(self):
        result = subprocess.CompletedProcess([], 0, '{"task_id":"abc","status":"running"}', "")
        with patch.object(system_actions.subprocess, "run", return_value=result) as run:
            system_actions.start("install", "htop", "a" * 64)
        self.assertEqual(run.call_args.args[0][-3:], ["start-install", "htop", "a" * 64])
        with patch.object(system_actions.subprocess, "run") as run:
            with self.assertRaises(system_actions.SystemActionError):
                system_actions.start("install", "htop", "invalid")
        run.assert_not_called()

    def test_helper_error_code_is_mapped_to_http_status(self):
        result = subprocess.CompletedProcess([], 403, "", '{"error":"protected package","code":403}')
        with patch.object(system_actions.subprocess, "run", return_value=result):
            with self.assertRaises(system_actions.SystemActionError) as caught:
                system_actions.start("remove", "openssh-server", "f" * 64)
        self.assertEqual(caught.exception.status_code, 403)
        self.assertIn("protected", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
