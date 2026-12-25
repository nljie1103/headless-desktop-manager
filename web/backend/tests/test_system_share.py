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
        for change in [dict(protocol="wayland"),dict(output="xvfb"),dict(access="bad"),
                       dict(access="rdp"),dict(desktop="external"),dict(manager="bad")]:
            self.assertTrue(issues(dict(SYSTEM,**change)))
        self.assertFalse(issues(dict(SYSTEM,mode="virtual",manager="none",desktop="external",access="rdp")))

    def test_switch_access_without_overwriting_boot(self):
        for access in ("web","rustdesk","web-rustdesk"):
            self.assertTrue(controller.same_boot_config(SYSTEM,dict(SYSTEM,access=access)))
        for key,value in [("manager","lightdm-auto"),("output","vkms"),("desktop","gnome"),("access","rdp")]:
            self.assertFalse(controller.same_boot_config(SYSTEM,dict(SYSTEM,**{key:value})))

    def test_web_only(self):
        profile=dict(SYSTEM,desktop="gnome",manager="gdm3",output="dummy",access="web")
        for manager in ("gdm3","lightdm","sddm","gdm3-auto","lightdm-auto","sddm-auto"):
            for access in ("web","rustdesk","web-rustdesk"):
                self.assertEqual(controller.policy.issues(dict(profile,manager=manager,access=access)),[])
        with patch.object(bridge,"run",side_effect=["2 alice",INFO,"gdm.service","active"]) as run, patch.object(
                bridge.pwd,"getpwuid",return_value=SimpleNamespace(pw_name="alice")):
            self.assertEqual(bridge.seat(profile),("2","alice",1000,":1"))
            self.assertNotIn("rustdesk",str(run.call_args_list))

    def test_gdm_preserves_other_settings(self):
        text=host.ini("[daemon]\nWaylandEnable=true\n[security]\nDisallowTCP=true\n","daemon",{"WaylandEnable":"false"})
        self.assertIn("WaylandEnable=false",text)
        self.assertIn("DisallowTCP=true",text)
        with self.assertRaisesRegex(ValueError,"custom"):
            host.ini("[daemon]\nAutomaticLogin=alice","daemon",{"AutomaticLogin":"hdm-seat"})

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

    def test_unattended_only_for_managed_user(self):
        self.assertFalse(controller.policy.issues(dict(SYSTEM,manager="lightdm-auto")))
        self.assertTrue(controller.policy.issues(dict(SYSTEM,manager="lightdm-auto",mode="virtual")))
        self.assertEqual(bridge.query_required("lightdm"),"1")
        with patch.object(bridge.pwd,"getpwuid",return_value=SimpleNamespace(pw_name="alice")):
            with self.assertRaisesRegex(ValueError,"account"):
                bridge.query_required("lightdm-auto")
            with patch.object(bridge,"run",side_effect=["2 alice",INFO]), self.assertRaisesRegex(ValueError,"account"):
                bridge.seat(dict(SYSTEM,manager="lightdm-auto"))
        with patch.object(bridge.pwd,"getpwuid",return_value=SimpleNamespace(pw_name="hdm-seat")):
            self.assertEqual(bridge.query_required("lightdm-auto"),"0")

    def test_dedicated_account_validation(self):
        user=SimpleNamespace(pw_uid=1050,pw_gid=1050,pw_dir="/home/hdm-seat")
        with tempfile.TemporaryDirectory() as tmp, patch.object(host,"ROOT",Path(tmp)), \
                patch.object(host.pwd,"getpwnam",return_value=user), patch.object(host.grp,"getgrgid",
                return_value=SimpleNamespace(gr_name="hdm-seat")), patch.object(host.os,"getgrouplist",
                return_value=[1050]) as groups, patch.object(host.subprocess,"run") as run:
            with self.assertRaisesRegex(ValueError,"account"):
                host.dedicated_user()
            run.assert_not_called()
            (Path(tmp)/"seat-uid").write_text("1050")
            run.return_value=SimpleNamespace(returncode=0,stdout="",stderr="")
            with self.assertRaisesRegex(ValueError,"account"):
                host.dedicated_user()
            run.return_value=SimpleNamespace(returncode=1,stdout="User hdm-seat is not allowed to run sudo on host.",stderr="")
            host.dedicated_user()
            groups.return_value=[1050,27]
            with self.assertRaisesRegex(ValueError,"account"):
                host.dedicated_user()

    def test_lightdm_plan_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths={"auto":Path(tmp)/"auto","target":Path(tmp)/"target"}
            def read(k):
                if paths[k].is_symlink():
                    return str(paths[k].readlink())
                return paths[k].read_text() if paths[k].exists() else None
            with patch.object(host,"BACKUP",Path(tmp)/"backup"), patch.object(host,"FILES",paths), \
                 patch.object(host,"snapshot",side_effect=read), patch.object(host,"dedicated_user") as user, \
                 patch.object(host,"plan",return_value={"auto":"test","target":"/graphical.target"}), \
                 patch.object(host.subprocess,"run"):
                profile=dict(SYSTEM,manager="lightdm-auto")
                host.apply("prepare",profile)
                user.assert_called_once()
                self.assertEqual(read("target"),"/graphical.target")
                host.apply("restore",profile)
                self.assertIsNone(read("auto"))
                self.assertIsNone(read("target"))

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
