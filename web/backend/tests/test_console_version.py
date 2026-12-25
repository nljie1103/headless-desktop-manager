import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location("verify_console", Path(__file__).resolve().parents[2]/"verify_console.py")
verify=importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)


class ServingVersionTests(unittest.TestCase):
    def test_stale_cwd_or_assets_fail_even_if_health_is_ok(self):
        root=Path("/opt/hdm/releases/v5.6.16")
        for folder,backend,html in [("5.6.12","5.6.16","5.6.16"),("5.6.16","5.6.12","5.6.16"),
                                     ("5.6.16","5.6.16","5.6.12"),("5.6.16","5.6.16","5.6.16")]:
            cwd=Path("/opt/hdm/releases/v"+folder+"/web/backend")
            with patch.object(verify.subprocess,"check_output",return_value="123"), patch.object(
                Path,"resolve",return_value=cwd), patch.object(verify.urllib.request,"build_opener") as opener:
                opener.return_value.open.side_effect=[
                    io.BytesIO(json.dumps(dict(status="ok",service="hdm-web-api",web_version=backend)).encode()),
                    io.BytesIO(f'<meta name="hdm-version" content="{html}">'.encode())]
                if "5.6.12" in (folder,backend,html):
                    with self.assertRaises(ValueError):
                        verify.check(root,"http://127.0.0.1/demo","5.6.16")
                else:
                    verify.check(root,"http://127.0.0.1/demo","5.6.16")
