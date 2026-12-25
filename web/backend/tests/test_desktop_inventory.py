from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hdm_web.desktop_inventory import (
    DesktopInventoryError,
    _active_graphical_sessions,
    _display_manager,
    _installed_packages,
    _sessions,
    detect_desktop_environment,
)


class DesktopInventoryTests(unittest.TestCase):
    def test_package_inventory_uses_fixed_dpkg_query_and_parses_installed_only(self):
        result = subprocess.CompletedProcess(
            args=[], returncode=0,
            stdout="gnome-shell\tii  46.0 amd64\nxfce4-session\tii  4.18 amd64\nplasma-desktop\tun  5.27 amd64\n",
            stderr="",
        )
        with patch("hdm_web.desktop_inventory.subprocess.run", return_value=result) as run:
            packages = _installed_packages()
        self.assertEqual(packages, {"gnome-shell", "xfce4-session"})
        args, kwargs = run.call_args
        self.assertEqual(args[0][:2], ["/usr/bin/dpkg-query", "-W"])
        self.assertFalse(kwargs["shell"])
        self.assertEqual(kwargs["timeout"], 8)

    def test_package_inventory_fails_closed_on_command_error(self):
        result = subprocess.CompletedProcess(args=[], returncode=2, stdout="", stderr="private")
        with patch("hdm_web.desktop_inventory.subprocess.run", return_value=result):
            with self.assertRaises(DesktopInventoryError):
                _installed_packages()

    def test_session_inventory_reads_desktop_name_and_ignores_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "xfce.desktop").write_text("[Desktop Entry]\nName=Xfce Session\n")
            (root / "alias.desktop").symlink_to(root / "xfce.desktop")
            sessions = _sessions(root, "Xorg")
        self.assertEqual(sessions, [{"id": "xfce", "name": "Xfce Session", "protocol": "Xorg"}])

    def test_active_graphical_sessions_only_include_x11_and_wayland_user_sessions(self):
        listed = subprocess.CompletedProcess(
            args=[], returncode=0, stdout="1 1000 alice seat0 tty2\n2 1000 alice - pts/0\n", stderr=""
        )
        x11 = subprocess.CompletedProcess(
            args=[], returncode=0,
            stdout="Name=alice\nType=x11\nClass=user\nState=active\nActive=yes\nRemote=no\nDisplay=:0\nSeat=seat0\nService=gdm-password\n",
            stderr="",
        )
        tty = subprocess.CompletedProcess(
            args=[], returncode=0, stdout="Name=alice\nType=tty\nClass=user\nState=active\n", stderr=""
        )
        with patch("hdm_web.desktop_inventory._run_fixed", side_effect=[listed, x11, tty]) as run:
            result = _active_graphical_sessions()
        self.assertTrue(result["available"])
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["items"][0]["protocol"], "Xorg")
        self.assertTrue(result["items"][0]["active"])
        self.assertEqual(run.call_args_list[1].args[0][2], "1")

    def test_active_session_inventory_fails_soft_when_logind_is_unavailable(self):
        with patch("hdm_web.desktop_inventory._run_fixed", side_effect=OSError):
            result = _active_graphical_sessions()
        self.assertFalse(result["available"])
        self.assertEqual(result["items"], [])

    def test_display_manager_reports_resolved_systemd_state(self):
        result = subprocess.CompletedProcess(
            args=[], returncode=0,
            stdout="Id=gdm.service\nLoadState=loaded\nActiveState=active\nSubState=running\n",
            stderr="",
        )
        with patch("hdm_web.desktop_inventory._run_fixed", return_value=result):
            manager = _display_manager()
        self.assertEqual(manager, {"service": "gdm", "state": "active", "substate": "running"})

    def test_detect_current_separately_from_installed(self):
        from hdm_web.desktop_inventory import detected_values
        active={"items":[dict(active=True,remote=False,seat="seat0",desktop="ubuntu-xorg",protocol="Xorg")]}
        cards={"installed":{"physical":False,"vkms":False},"connected":[]}
        manager={"service":"gdm","state":"active"}
        self.assertEqual(detected_values(active,manager,cards),dict(manager="gdm3",protocol="xorg",desktop="gnome"))
        active["items"]*=2
        self.assertEqual(detected_values(active,manager,cards),dict(manager="gdm3"))

    def test_inventory_keeps_installed_and_active_state_separate(self):
        with patch("hdm_web.desktop_inventory._installed_packages", return_value={"gnome-shell"}), patch(
            "hdm_web.desktop_inventory._sessions", side_effect=[[], [{"id": "gnome-wayland", "name": "GNOME", "protocol": "Wayland"}]]
        ), patch("hdm_web.desktop_inventory._active_graphical_sessions", return_value={
            "available": True, "items": [{"session_id": "4", "protocol": "Wayland", "active": True}], "truncated": False, "reason": None
        }), patch("hdm_web.desktop_inventory._display_manager", return_value={
            "service": "gdm", "state": "active", "substate": "running"
        }):
            inventory = detect_desktop_environment()
        self.assertTrue(inventory["environments"][0]["installed"])
        self.assertEqual(inventory["sessions"]["Wayland"][0]["id"], "gnome-wayland")
        self.assertEqual(inventory["active_graphical_sessions"]["items"][0]["protocol"], "Wayland")
        self.assertEqual(inventory["display_manager"]["service"], "gdm")
        self.assertFalse(inventory["capabilities"]["install"])
        self.assertFalse(inventory["capabilities"]["switch"])
        self.assertFalse(inventory["capabilities"]["uninstall"])


if __name__ == "__main__":
    unittest.main()
