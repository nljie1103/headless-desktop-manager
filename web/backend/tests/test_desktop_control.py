import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"privileged"))
import hdm_desktop_control as controller
import hdm_task_io as io
sys.path.pop(0)


class DesktopControlTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for change in [patch.object(controller,"CONTROL",Path(tmp.name)),
                       patch.object(controller,"PROFILE",Path(tmp.name)/"profile.json"),
                       patch.object(controller,"active",return_value=False)]:
            change.start()
            self.addCleanup(change.stop)

    def call(self,*args):
        if len(args)==3:
            p=controller.policy.upgrade(dict(desktop=args[1],protocol=args[2]))
            args=[args[0],*(p[k] for k in controller.policy.KEYS)]
        return controller.control(list(args),io,ValueError)

    def test_no_implicit_choice_or_stale_start(self):
        with patch.object(controller.subprocess,"run") as run:
            with self.assertRaises(ValueError):
                self.call("start","xfce","xorg")
            self.call("select","gnome","wayland")
            with self.assertRaises(ValueError):
                self.call("start","gnome","xorg")
            with self.assertRaises(ValueError):
                self.call("select","mate","wayland")
            run.assert_not_called()

    def test_choice_does_not_start_session(self):
        for env in ("xfce","gnome"):
            for protocol in ("wayland","xorg"):
                with patch.object(controller.subprocess,"run") as run:
                    self.call("select",env,protocol)
                    run.assert_not_called()
                    self.call("start",env,protocol)
                    command=run.call_args.args[0]
                    self.assertEqual(command[-6:-1],[controller.INSTALL,"web","tigervnc",protocol,env])
                    self.assertIn("--no-block",command)

    def test_external_never_starts_managed_unit(self):
        self.call("select","external","vnc")
        with self.assertRaises(ValueError):
            self.call("start","external","vnc")

    def test_system_web_uses_existing_display(self):
        selection=["system","gnome","xorg","gdm3","dummy","web"]
        with patch.object(controller.subprocess,"run") as run:
            self.call("select",*selection)
            run.assert_not_called()
            for operation,expected in (("deploy","deploy"),("start","web")):
                self.call(operation,*selection)
                self.assertEqual(run.call_args.args[0][-5:],[expected,"dummy","xorg","gnome","-"])
