"""Exercise the package-selection branch without package or host operations."""
from pathlib import Path
import subprocess
import unittest


class DeploymentTests(unittest.TestCase):
    def simulate(self, access):
        script=(Path(__file__).resolve().parents[2]/"install-desktop.sh").read_text()
        branch=script.split('  packages=(xserver-xorg-core',1)[1].split('  stage=deployment',1)[0]
        self.assertNotIn('apt-get',branch)
        self.assertNotIn('systemctl',branch)
        command="""
set -eu
install_missing() { printf '%s\\n' "$@"; }
ensure_rustdesk() { echo rustdesk; }
desktop=gnome
output=dummy
manager=gdm3
remote=$1
packages=(xserver-xorg-core""" + branch
        return subprocess.check_output(["bash","-c",command,"deploy",access],text=True).splitlines()

    def test_browser_only(self):
        packages=self.simulate("web")
        for name in ("gnome-session","gdm3","xserver-xorg-video-dummy","tigervnc-scraping-server"):
            self.assertIn(name,packages)
        self.assertNotIn("rustdesk",packages)

    def test_dual_and_native(self):
        dual=self.simulate("web-rustdesk")
        self.assertIn("rustdesk",dual)
        self.assertIn("tigervnc-scraping-server",dual)
        native=self.simulate("rustdesk")
        self.assertIn("rustdesk",native)
        self.assertNotIn("tigervnc-scraping-server",native)
