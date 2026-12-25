from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "privileged" / "hdm-web-system"
LOADER = importlib.machinery.SourceFileLoader("hdm_web_system_helper", str(SCRIPT))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
helper = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(helper)


class SystemHelperTests(unittest.TestCase):
    def test_completed_worker_wins_against_stale_poll(self):
        with patch.object(helper, "read_json", side_effect=[
                {"status":"running","started_at":1}, {"status":"success"}]), \
                patch.object(helper,"lock_file") as lock, patch.object(helper,"atomic_json") as save, \
                patch.object(helper,"log_tail",return_value=""):
            self.assertEqual(helper.task_status()["status"],"success")
            lock.return_value.close.assert_called_once()
            save.assert_not_called()

    def test_history_and_redaction(self):
        import tempfile
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"log"
            with path.open("a") as stream:
                script = "print('line 12345678\\n'*300); print('https://test:secret@example.org/?token=abcdef')"
                result=helper.task_io.run_logged([sys.executable,"-c",script],stream,10,1024)
            self.assertEqual(result.returncode,0)
            self.assertLessEqual(path.stat().st_size,1024)
            self.assertNotIn("secret",path.read_text())
            self.assertNotIn("abcdef",path.read_text())
            for i in range(52):
                helper.task_io.archive(Path(tmp),{"task_id":str(i),"status":"success"},path)
            history=helper.task_io.history(Path(tmp))
            self.assertEqual(len(history),50)
            self.assertEqual(history[0]["task_id"],"51")

    def test_fixed_service_and_desktop_operations(self):
        with self.assertRaises(helper.ActionError):
            helper.rustdesk("reload")
        with self.assertRaises(helper.ActionError):
            helper.launch_desktop("other.desktop")
        result=subprocess.CompletedProcess([],0,"ActiveState=active",None)
        with patch.object(helper,"run_fixed", return_value=result) as run:
            self.assertEqual(helper.rustdesk("restart")["ActiveState"],"active")
            self.assertEqual(run.call_args_list[0].args[0], [helper.SYSTEMCTL,"restart","rustdesk.service"])

    def _plan(self, action, package, output, present=False, code=0):
        completed = subprocess.CompletedProcess([], code, output, None)
        with patch.object(Path, "is_file", return_value=True), \
             patch.object(helper, "installed", return_value=present), \
             patch.object(helper, "run_fixed", return_value=completed) as run:
            result = helper.build_plan(action, package)
        return result, run

    def test_rejects_shell_fragments_and_option_injection(self):
        for value in (";id", "$(id)", "../etc/passwd", "-f", "firefox;rm", "Firefox", "pkg=1.2"):
            with self.subTest(value=value), self.assertRaises(helper.ActionError):
                helper.package_name(value)

    def test_install_plan_reports_exact_changes_and_never_accepts_removals(self):
        result, run = self._plan(
            "install", "firefox",
            "Inst firefox (1.0 repo [amd64])\nInst libfoo (2.0 repo [amd64])\nNeed to get 12.0 MB of archives.\nAfter this operation, 34.0 MB of additional disk space will be used.\n",
        )
        self.assertEqual(result["changes"]["install"], ["firefox", "libfoo"])
        self.assertEqual(result["download_size"], "12.0 MB")
        self.assertEqual(result["disk_change"], "34.0 MB")
        self.assertEqual(run.call_args.args[0][0], helper.APT_GET)
        self.assertIn("--print-uris", run.call_args.args[0])
        self.assertFalse(run.call_args.kwargs.get("shell", False))
        self.assertEqual(run.call_args.args[0][-1], "firefox")

    def test_print_uris_summary_is_parsed_for_changes_and_size(self):
        output = chr(10).join([
            "The following NEW packages will be installed:",
            "  htop libfoo",
            "0 upgraded, 2 newly installed, 0 to remove and 0 not upgraded.",
            "Need to get 171 kB of archives.",
            "After this operation, 434 kB of additional disk space will be used.",
            "'https://repo.example/htop.deb' htop.deb 171412 MD5Sum:abc",
        ])
        result, _ = self._plan("install", "htop", output)
        self.assertEqual(result["changes"]["install"], ["htop", "libfoo"])
        self.assertEqual(result["download_size"], "171 kB")
        self.assertEqual(result["disk_change"], "434 kB")

    def test_preview_fingerprint_changes_when_apt_resolves_a_different_version(self):
        first_output = chr(10).join([
            "The following NEW packages will be installed:",
            "  htop",
            "0 upgraded, 1 newly installed, 0 to remove and 0 not upgraded.",
            "Need to get 171 kB of archives.",
            "After this operation, 434 kB of additional disk space will be used.",
            "'https://repo.example/htop_3.2.deb' htop.deb 171412 MD5Sum:abc",
        ])
        second_output = first_output.replace("htop_3.2.deb", "htop_3.3.deb").replace("MD5Sum:abc", "MD5Sum:def")
        first, _ = self._plan("install", "htop", first_output)
        second, _ = self._plan("install", "htop", second_output)
        self.assertNotEqual(first["plan_hash"], second["plan_hash"])
        self.assertNotIn("repo.example", str(first))

    def test_install_plan_rejects_any_implicit_package_removal(self):
        with patch.object(Path, "is_file", return_value=True), \
             patch.object(helper, "installed", return_value=False), \
             patch.object(helper, "run_fixed", return_value=subprocess.CompletedProcess([], 0, "Inst firefox (1.0)\nRemv old-browser [2.0]\n", None)):
            with self.assertRaisesRegex(helper.ActionError, "移除现有软件包"):
                helper.build_plan("install", "firefox")

    def test_remove_plan_rejects_removing_dependencies(self):
        with patch.object(Path, "is_file", return_value=True), \
             patch.object(helper, "installed", return_value=True), \
             patch.object(helper, "run_fixed", return_value=subprocess.CompletedProcess([], 0, "Remv firefox [1.0]\nRemv shared-library [2.0]\n", None)):
            with self.assertRaisesRegex(helper.ActionError, "其他软件包"):
                helper.build_plan("remove", "firefox")

    def test_remove_plan_allows_only_the_explicit_package(self):
        result, _ = self._plan("remove", "firefox", "Remv firefox [1.0]\n", present=True)
        self.assertEqual(result["changes"]["remove"], ["firefox"])
        self.assertIn("不执行 purge 或 autoremove", result["warning"])

    def test_optional_desktop_apps_use_read_only_simulation(self):
        result,run=self._plan("remove","gnome-calculator","Remv gnome-calculator [1.0]\n",present=True)
        self.assertIn("--simulate",run.call_args.args[0])
        self.assertEqual(result["changes"]["remove"],["gnome-calculator"])
        self.assertTrue(helper.is_protected("gnome-shell"))

    def test_protected_base_packages_cannot_be_removed(self):
        with patch.object(Path, "is_file", return_value=True), patch.object(helper, "installed", return_value=True):
            for package in ("openssh-server", "systemd", "linux-image-generic", "libc6"):
                with self.subTest(package=package), self.assertRaisesRegex(helper.ActionError, "保护的基础系统组件"):
                    helper.build_plan("remove", package)

    def test_already_installed_package_returns_noop_plan(self):
        with patch.object(Path, "is_file", return_value=True), patch.object(helper, "installed", return_value=True), patch.object(helper, "run_fixed") as run:
            result = helper.build_plan("install", "firefox")
        self.assertTrue(result["already_installed"])
        run.assert_not_called()

    def test_worker_rejects_a_forged_invocation_id_not_owned_by_the_transient_unit(self):
        task_id = "a" * 32
        state = {"task_id": task_id, "unit": "hdm-web-software-" + task_id + ".service", "status": "running"}
        with patch.dict(os.environ, {"INVOCATION_ID": "b" * 32}), \
             patch.object(helper, "read_json", return_value=state), \
             patch.object(helper, "run_fixed", return_value=subprocess.CompletedProcess([], 0, "c" * 32, None)):
            with self.assertRaisesRegex(helper.ActionError, "systemd 任务不匹配"):
                helper.worker("install", "firefox", task_id)

    def test_start_action_uses_only_the_fixed_transient_systemd_worker(self):
        class Lock:
            def close(self):
                pass
        plan = {"action": "install", "package": "htop", "already_installed": False, "changes": {"install": ["htop"], "remove": []}, "plan_hash": "f" * 64}
        completed = subprocess.CompletedProcess([], 0, "", None)
        with patch.object(helper, "build_plan", return_value=plan), \
             patch.object(helper, "lock_file", return_value=Lock()), \
             patch.object(helper, "read_json", return_value={"status": "idle"}), \
             patch.object(helper, "atomic_json") as save, \
             patch.object(helper, "reset_log"), \
             patch.object(helper, "append_log"), \
             patch.object(helper.secrets, "token_hex", return_value="a" * 32), \
             patch.object(helper, "run_fixed", return_value=completed) as run:
            result = helper.start_action("install", "htop", "f" * 64)
        self.assertEqual(result["status"], "running")
        self.assertEqual(result["unit"], "hdm-web-software-" + "a" * 32 + ".service")
        command = run.call_args.args[0]
        self.assertIn("--no-block", command)
        self.assertEqual(command[0], helper.SYSTEMD_RUN)
        self.assertEqual(command[-4:], ["worker", "install", "htop", "a" * 32])
        self.assertIn(str(helper.HELPER), command)
        self.assertTrue(save.called)

    def test_start_action_rejects_a_preview_that_no_longer_matches_apt(self):
        with patch.object(helper, "build_plan", return_value={"action": "install", "package": "htop", "plan_hash": "b" * 64}), \
             patch.object(helper, "lock_file") as lock:
            with self.assertRaisesRegex(helper.ActionError, "计划已变化"):
                helper.start_action("install", "htop", "a" * 64)
        lock.assert_not_called()

    def test_start_action_refuses_when_the_package_task_lock_is_busy(self):
        with patch.object(helper, "build_plan", return_value={"action": "install", "package": "htop", "plan_hash": "f" * 64}), \
             patch.object(helper, "lock_file", return_value=None), \
             patch.object(helper, "run_fixed") as run:
            with self.assertRaisesRegex(helper.ActionError, "另一个系统软件任务正在执行"):
                helper.start_action("install", "htop", "f" * 64)
        run.assert_not_called()

    def test_worker_cancels_if_apt_plan_changes_after_task_creation(self):
        class Lock:
            def close(self):
                pass
        task_id = "a" * 32
        invocation_id = "b" * 32
        state = {
            "task_id": task_id,
            "unit": "hdm-web-software-" + task_id + ".service",
            "status": "running",
            "plan_hash": "f" * 64,
        }
        with patch.dict(os.environ, {"INVOCATION_ID": invocation_id}), \
             patch.object(helper, "read_json", side_effect=[state, state, state]), \
             patch.object(helper, "run_fixed", return_value=subprocess.CompletedProcess([], 0, invocation_id, None)), \
             patch.object(helper, "lock_file", return_value=Lock()), \
             patch.object(helper, "build_plan", return_value={"plan_hash": "c" * 64}), \
             patch.object(helper, "atomic_json") as save, \
             patch.object(helper, "append_log"), \
             patch.object(helper.subprocess, "run") as apt:
            with self.assertRaisesRegex(helper.ActionError, "计划在任务启动前发生变化"):
                helper.worker("install", "htop", task_id)
        self.assertEqual(state["status"], "failed")
        save.assert_called_once()
        apt.assert_not_called()

    def test_worker_refuses_direct_invocation_without_systemd_invocation_id(self):
        with patch.dict(os.environ, {"INVOCATION_ID": ""}):
            with self.assertRaisesRegex(helper.ActionError, "只能由 systemd"):
                helper.worker("install", "firefox", "a" * 32)

    def test_task_logs_redact_repository_credentials_and_query_secrets(self):
        value = "Get:1 https://deploy-user:secret-pass@example.test/repo stable InRelease?token=abc123&x=1"
        redacted = helper.redact_text(value)
        self.assertNotIn("secret-pass", redacted)
        self.assertNotIn("abc123", redacted)
        self.assertIn("https://[redacted]@example.test", redacted)

    def test_desktop_and_remote_access_packages_are_protected_from_generic_removal(self):
        with patch.object(Path, "is_file", return_value=True), patch.object(helper, "installed", return_value=True):
            for package in ("gdm3", "lightdm", "xserver-xorg-core", "rustdesk", "tigervnc-standalone-server"):
                with self.subTest(package=package), self.assertRaisesRegex(helper.ActionError, "保护的基础系统组件"):
                    helper.build_plan("remove", package)

    def test_status_never_accepts_a_caller_selected_unit_name(self):
        with patch.object(helper, "read_json", return_value={"status": "running", "unit": "attacker.service", "started_at": 0}), \
             patch.object(helper, "lock_file", return_value=None), \
             patch.object(helper, "log_tail", return_value=""), \
             patch.object(helper, "run_fixed") as run:
            result = helper.task_status()
        run.assert_not_called()
        self.assertEqual(result["unit"], "attacker.service")


if __name__ == "__main__":
    unittest.main()
