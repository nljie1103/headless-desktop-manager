from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


class SystemAgentPolicyTests(unittest.TestCase):
    def test_installer_grants_only_the_fixed_root_helper_to_hdm_web(self):
        installer = (ROOT / "web/install-system-agent.sh").read_text()
        self.assertIn('ROOT=$(cd -- "$(dirname -- "$0")/.." && pwd -P)', installer)
        self.assertIn('cd "$ROOT"', installer)
        self.assertIn('if [[ -L $managed_dir', installer)
        self.assertIn('chown root:"$account" "$managed_file"', installer)
        self.assertIn('stat -c \'%u\' "$managed_dir"', installer)
        self.assertIn('[[ $account == hdm-web ]]', installer)
        self.assertIn('$account ALL=(root) NOPASSWD: /usr/local/sbin/hdm-web-system', installer)
        self.assertNotIn('NOPASSWD: ALL', installer)
        self.assertIn('visudo -cf', installer)

    def test_agent_source_resolves_outside_checkout(self):
        import subprocess
        installer = ROOT / "web/install-system-agent.sh"
        setup = installer.read_text().splitlines()[4:6]
        result = subprocess.run(["bash","-ec", "\n".join(setup + ["test -f web/backend/privileged/hdm-web-system"]), str(installer)],cwd="/")
        self.assertEqual(result.returncode, 0)

    def test_console_installer_provisions_the_system_agent(self):
        installer = (ROOT / "web/install-console-service.sh").read_text()
        self.assertIn('bash "$ROOT/web/install-system-agent.sh" hdm-web', installer)

    def test_uninstaller_validates_and_removes_only_the_exact_system_agent_files(self):
        uninstaller = (ROOT / "web/uninstall-console-service.sh").read_text()
        self.assertIn('/etc/sudoers.d/hdm-web-system', uninstaller)
        self.assertIn('/usr/local/sbin/hdm-web-system', uninstaller)
        self.assertIn('Fixed-operation root helper for HDM Web software package tasks.', uninstaller)
        self.assertIn('hdm-web ALL=(root) NOPASSWD: /usr/local/sbin/hdm-web-system', uninstaller)

    def test_web_online_update_installs_new_agent_after_switching_to_new_release(self):
        entry = (ROOT / "hdm.sh").read_text()
        self.assertIn('printenv HDM_UPDATE_LOCK_HELD', entry)
        self.assertIn('systemd-run --quiet --pipe --wait --collect -- /usr/bin/bash "$HDM_ROOT/web/install-system-agent.sh" hdm-web', entry)

    def test_privileged_helper_has_no_caller_selected_command_or_shell(self):
        helper = (ROOT / "web/backend/privileged/hdm-web-system").read_text()
        self.assertIn('{"plan-install","plan-remove"}', helper)
        self.assertIn('{"start-install","start-remove"}', helper)
        self.assertIn('shell=False', helper)
        self.assertNotIn('shell=True', helper)
        self.assertNotIn('os.system(', helper)


if __name__ == "__main__":
    unittest.main()
