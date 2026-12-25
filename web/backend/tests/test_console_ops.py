import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"privileged"))
import hdm_console_ops as ops
sys.path.pop(0)
from hdm_web.desktop_inventory import graphics_inventory


class ConsoleOperations(unittest.TestCase):
    def test_mirrors_only_main_archive(self):
        for text,deb822 in (("URIs: http://mirrors.cloud.aliyuncs.com/ubuntu/",True),("deb http://cn.archive.ubuntu.com/ubuntu jammy main",False),
                            ("URIs: https://deb.debian.org/debian/",True)):
            self.assertIn("mirrors.ustc.edu.cn",ops.rewrite(text,"ustc",deb822))
        for text in ("deb http://security.ubuntu.com/ubuntu jammy-security main",
                     "# deb http://archive.ubuntu.com/ubuntu jammy main",
                     "deb https://vendor.test/debian bookworm main"):
            self.assertEqual(text,ops.rewrite(text,"aliyun",False))

    def test_restore_on_index_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"sources.list"
            text="deb https://deb.debian.org/debian bookworm main"
            path.write_text(text)
            with patch.object(ops,"BACKUP",Path(tmp)/"backup"),patch.object(ops,"sources",
                side_effect=lambda: {"main":(path,path.read_text(),0o644)}),patch.object(ops.subprocess,"run") as run:
                run.side_effect=subprocess.CalledProcessError(1,"apt-get")
                with self.assertRaises(ValueError):
                    ops.mirror_job("tuna")
                self.assertEqual(path.read_text(),text)
                self.assertFalse(ops.BACKUP.exists())
                run.side_effect=None
                ops.mirror_job("tuna")
                self.assertIn("tsinghua",path.read_text())
                ops.mirror_job("aliyun")
                self.assertIn("mirrors.aliyun.com",path.read_text())
                run.side_effect=subprocess.CalledProcessError(1,"apt-get")
                with self.assertRaises(ValueError):
                    ops.mirror_job("ustc")
                self.assertIn("mirrors.aliyun.com",path.read_text())
                run.side_effect=None
                ops.mirror_job("restore")
                self.assertEqual(text,path.read_text())

    def test_fixed_permissions_and_password_transport(self):
        with patch.object(ops.subprocess,"run") as run,patch.object(ops,"rust_status",return_value={"permissions":{"allow-remote-config-modification":"Y"}}):
            run.return_value.returncode=0
            with self.assertRaises(ValueError):
                ops.execute(dict(action="permission",flag="other",value="Y"))
            run.assert_not_called()
            ops.execute(dict(action="permission",flag="allow-remote-config-modification",value="Y"))
            self.assertEqual(run.call_args.kwargs["input"].splitlines(),["allow-remote-config-modification","Y"])
            ops.execute(dict(action="password",password="fixture-not-real"))
            self.assertNotIn("fixture-not-real",str(run.call_args.args))

    def test_local_permission_modes_and_key_redaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/".config/rustdesk/RustDesk2.toml"
            path.parent.mkdir(parents=True)
            for mode,raw,expected in [("view","Y","N"),("full","N","Y"),("custom","N","N"),("custom","Y","Y")]:
                path.write_text(f'[options]\naccess-mode="{mode}"\nallow-remote-config-modification="{raw}"\nkey="sentinel"')
                result=ops.local_options(Path(tmp))
                self.assertEqual(result["permissions"]["allow-remote-config-modification"],expected)
                self.assertNotIn("sentinel",str(result))

    def test_card_is_not_a_connected_monitor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"card0").mkdir()
            (root/"card0-HDMI-A-1").mkdir()
            connector=root/"card0-HDMI-A-1/status"
            for status in ("connected","disconnected"):
                connector.write_text(status)
                data=graphics_inventory({"xserver-xorg-core"},{},[],root)
                self.assertEqual(len(data["cards"]),1)
                self.assertEqual(data["installed"]["physical"],status=="connected")
                self.assertTrue(data["installed"]["xorg"])
