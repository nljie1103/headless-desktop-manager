import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"privileged"))
import hdm_system_session as bridge
import hdm_host_plan as host
import hdm_desktop_control as controller
sys.path.pop(0)

SYSTEM=dict(mode="system",desktop="xfce",protocol="xorg",manager="keep",output="keep",access="web-rustdesk")
INFO="Active=yes\nClass=user\nType=x11\nRemote=no\nSeat=seat0\nLockedHint=no\nDisplay=:1.0\nUser=1000"


class SystemTests(unittest.TestCase):
    def test_policy(self):
        issues=controller.policy.issues
        for desktop in ("gnome","xfce","mate","kde"):
            for manager in ("keep","none","gdm3","lightdm","sddm"):
                for output in ("keep","dummy","physical","vkms"):
                    self.assertFalse(issues(dict(SYSTEM,desktop=desktop,manager=manager,output=output)))
        for change in [dict(protocol="wayland"),dict(output="xvfb"),dict(access="web"),
                       dict(access="rdp"),dict(desktop="external"),dict(manager="bad")]:
            self.assertTrue(issues(dict(SYSTEM,**change)))
        self.assertFalse(issues(dict(SYSTEM,mode="virtual",manager="none",desktop="external",access="rdp")))

    def test_one_active_seat(self):
        with patch.object(bridge,"run",side_effect=["2 alice",INFO,"active"]), patch.object(
                bridge.pwd,"getpwuid",return_value=SimpleNamespace(pw_name="alice")):
            self.assertEqual(bridge.seat(SYSTEM),("2","alice",1000,":1"))

    def test_reject_ambiguous_and_locked(self):
        for values in [["2 alice\n3 bob",INFO,INFO],["2",INFO.replace("x11","wayland")],
                       ["2",INFO.replace("LockedHint=no","LockedHint=yes")],
                       ["2",INFO.replace("Remote=no","Remote=yes")],["2",INFO.replace(":1.0",":1a0")]]:
            with patch.object(bridge,"run",side_effect=values), self.assertRaises(ValueError):
                bridge.seat(SYSTEM)

    def test_single_capture_display(self):
        bridge.check_capture([[b"DISPLAY=:1.0"]],":1")
        bridge.check_capture([[b"DISPLAY=:1"]],":1")
        for servers in [[],[[]],[[b"DISPLAY=:10"]],[[b"DISPLAY=:1"],[b"DISPLAY=:1"]]]:
            with self.assertRaisesRegex(ValueError,"capture"):
                bridge.check_capture(servers,":1")

    def test_output(self):
        with patch.object(bridge,"run",return_value="Monitors: 2\n0: HDMI-1\n1: HDMI-2"), self.assertRaises(ValueError):
            bridge.check_output("keep")
        with patch.object(bridge,"run",return_value="Monitors: 1\n0: DUMMY0"):
            bridge.check_output("dummy")

    def test_boot_backup_and_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"manager"
            path.write_text("old")
            with patch.object(host,"BACKUP",Path(tmp)/"backup"), patch.object(host,"FILES",{"manager":path}), \
                 patch.object(host,"snapshot",side_effect=lambda k:path.read_text()), \
                 patch.object(host,"plan",return_value={"manager":"new"}), patch.object(host.subprocess,"run"):
                host.apply("prepare",SYSTEM)
                self.assertEqual(path.read_text(),"new")
                path.write_text("other")
                with self.assertRaisesRegex(ValueError,"drift"):
                    host.apply("restore",SYSTEM)
                self.assertEqual(path.read_text(),"other")
                path.write_text("new")
                host.apply("restore",SYSTEM)
                self.assertEqual(path.read_text(),"old")
                self.assertFalse(host.BACKUP.exists())
