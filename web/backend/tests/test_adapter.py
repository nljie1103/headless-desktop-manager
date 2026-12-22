from __future__ import annotations
import tempfile
import unittest
from pathlib import Path
from hdm_web.adapter import HDMCommandError, HDMReadOnlyAdapter
from hdm_web.config import Settings

class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.executable = self.root / "hdm-fake"
        self.executable.write_text("#!/usr/bin/env python3\nimport json,sys\nprint(json.dumps({'argument':sys.argv[1]}))\n")
        self.executable.chmod(0o700)
        self.adapter = HDMReadOnlyAdapter(Settings(self.executable, self.root / "token", 2))

    def tearDown(self):
        self.tmp.cleanup()

    def test_fixed_read_only_argument(self):
        self.assertEqual(self.adapter._read_json("--status-json")["argument"], "--status-json")

    def test_live_resources_uses_a_fixed_read_only_argument(self):
        self.executable.write_text("#!/bin/sh\necho '{\"schema\":1,\"cpu\":{\"usage_percent\":12.5}}'\n")
        self.executable.chmod(0o700)
        self.assertEqual(self.adapter.resources()["cpu"]["usage_percent"], 12.5)

    def test_software_inventory_validates_schema_and_lists(self):
        self.executable.write_text("#!/bin/sh\necho '{\"schema\":1,\"packages\":[],\"applications\":[]}'\n")
        self.executable.chmod(0o700)
        self.assertEqual(self.adapter.software()["schema"], 1)

    def test_desktop_chain_accepts_the_existing_array_contract(self):
        self.executable.write_text("""#!/bin/sh
echo '[{"name":"显示输出","state":"unknown"}]'
""")
        self.executable.chmod(0o700)
        self.assertEqual(self.adapter.desktop_chain()[0]["name"], "显示输出")

    def test_rejects_arbitrary_argument(self):
        with self.assertRaises(ValueError):
            self.adapter._read_json("install; id")

    def test_rejects_nonzero_and_does_not_echo_stderr(self):
        self.executable.write_text("#!/bin/sh\necho PRIVATE-DETAIL >&2\nexit 7\n")
        self.executable.chmod(0o700)
        with self.assertRaises(HDMCommandError) as caught:
            self.adapter.overview()
        self.assertNotIn("PRIVATE-DETAIL", str(caught.exception))

    def test_rejects_wrong_json_shape(self):
        self.executable.write_text("#!/bin/sh\necho '[]'\n")
        self.executable.chmod(0o700)
        with self.assertRaises(HDMCommandError):
            self.adapter.overview()

if __name__ == "__main__":
    unittest.main()
