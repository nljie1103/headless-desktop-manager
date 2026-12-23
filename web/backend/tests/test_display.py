from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from hdm_web.display import (
    DesktopDisplayController,
    DesktopDisplayError,
    UnsupportedDesktopResolution,
)


SAMPLE = """Screen 0: minimum 32 x 32, current 1280 x 720, maximum 32768 x 32768
VNC-0 connected primary 1280x720+0+0 0mm x 0mm
   511x416       59.71
   1280x720      59.86*
   1920x1080     59.96
"""


class DesktopDisplayControllerTests(unittest.TestCase):
    def make_controller(self):
        return DesktopDisplayController(
            ":1",
            "VNC-0",
            "",
            xrandr_path="/usr/bin/xrandr",
        )

    def test_status_parses_current_and_allowlisted_modes(self):
        controller = self.make_controller()
        with patch.object(controller, "_run", return_value=SAMPLE):
            result = controller.status()
        self.assertTrue(result["available"])
        self.assertEqual(result["current"], "1280x720")
        self.assertEqual(result["output"], "VNC-0")
        self.assertEqual(result["available_modes"], ["1280x720", "1920x1080"])

    def test_set_resolution_uses_fixed_argv_and_verifies_result(self):
        controller = self.make_controller()
        changed = SAMPLE.replace(
            "VNC-0 connected primary 1280x720+0+0",
            "VNC-0 connected primary 1920x1080+0+0",
        )
        changed = changed.replace("1280x720      59.86*", "1280x720      59.86")
        changed = changed.replace("1920x1080     59.96", "1920x1080     59.96*")
        with patch.object(controller, "_run", side_effect=[SAMPLE, "", changed]) as run:
            result = controller.set_resolution("1920x1080")
        self.assertEqual(result["current"], "1920x1080")
        run.assert_any_call(["--output", "VNC-0", "--mode", "1920x1080"])

    def test_expected_current_prevents_overwriting_an_external_resolution_change(self):
        controller = self.make_controller()
        with patch.object(controller, "_run", return_value=SAMPLE) as run:
            result = controller.set_resolution("1920x1080", expected_current="1600x900")
        self.assertFalse(result["changed"])
        self.assertEqual(result["reason"], "current_resolution_changed")
        self.assertEqual(result["current"], "1280x720")
        run.assert_called_once_with(["--query"])

    def test_expected_current_allows_a_verified_restore(self):
        controller = self.make_controller()
        changed = SAMPLE.replace(
            "VNC-0 connected primary 1280x720+0+0",
            "VNC-0 connected primary 1920x1080+0+0",
        )
        changed = changed.replace("1280x720      59.86*", "1280x720      59.86")
        changed = changed.replace("1920x1080     59.96", "1920x1080     59.96*")
        restored = SAMPLE
        with patch.object(controller, "_run", side_effect=[changed, "", restored]) as run:
            result = controller.set_resolution("1280x720", expected_current="1920x1080")
        self.assertTrue(result["changed"])
        self.assertEqual(result["current"], "1280x720")
        run.assert_any_call(["--output", "VNC-0", "--mode", "1280x720"])

    def test_rejects_unlisted_resolution_before_running_mutation(self):
        controller = self.make_controller()
        with patch.object(controller, "_run", return_value=SAMPLE) as run:
            with self.assertRaises(UnsupportedDesktopResolution):
                controller.set_resolution("1234x567")
        run.assert_called_once_with(["--query"])

    def test_rejects_command_injection_as_resolution(self):
        controller = self.make_controller()
        with patch.object(controller, "_run") as run:
            with self.assertRaises(UnsupportedDesktopResolution):
                controller.set_resolution("--output VNC-0")
        run.assert_not_called()

    def test_status_fails_closed_when_output_is_missing(self):
        controller = DesktopDisplayController(":1", "HDMI-1", "", "/usr/bin/xrandr")
        with patch.object(controller, "_run", return_value=SAMPLE):
            result = controller.status()
        self.assertFalse(result["available"])
        self.assertEqual(result["available_modes"], [])

    def test_fails_closed_when_multiple_outputs_are_ambiguous(self):
        controller = DesktopDisplayController(":1", "", "")
        multi_output = """Screen 0: minimum 32 x 32, current 2304 x 720, maximum 32768 x 32768
VNC-0 connected 1280x720+0+0 0mm x 0mm
   1280x720 60.00*
HDMI-1 connected 1024x768+1280+0 0mm x 0mm
   1024x768 60.00*
"""
        with patch.object(controller, "_run", return_value=multi_output):
            result = controller.status()
        self.assertFalse(result["available"])
        self.assertIn("多个显示输出", result["reason"])

    def test_rejects_remote_display_strings(self):
        controller = DesktopDisplayController("attacker.example:1", "", "")
        with self.assertRaises(DesktopDisplayError):
            controller.set_resolution("1280x720")


if __name__ == "__main__":
    unittest.main()
