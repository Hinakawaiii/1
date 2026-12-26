import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "dep_doctor.py")


def run_cli(args):
    return subprocess.run([sys.executable, "-B", SCRIPT] + args,
                          capture_output=True, text=True, cwd=ROOT)


class DepDoctorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, "pkg"), exist_ok=True)
        with open(os.path.join(self.tmp, "pkg", "__init__.py"), "w") as f:
            f.write("")
        with open(os.path.join(self.tmp, "requirements.txt"), "w", encoding="utf-8") as f:
            f.write("Pillow>=10.0\nrequests==2.32.0\nunused_pkg>=1.0\npytest\n")
        with open(os.path.join(self.tmp, "pkg", "app.py"), "w", encoding="utf-8") as f:
            f.write(
                "import os\n"
                "import json\n"
                "from PIL import Image\n"
                "import httpx\n"
                "import winreg\n"
                "try:\n"
                "    import fcntl\n"
                "except ImportError:\n"
                "    fcntl = None\n"
            )

    def test_check_detects_missing_unused_and_unguarded_platform(self):
        r = run_cli(["check", "--root", self.tmp, "--json"])
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)

        missing = [m["module"] for m in data["missing_from_requirements"]]
        self.assertIn("httpx", missing)
        self.assertNotIn("pil", missing)  # mapped via pkg_aliases to Pillow

        unused = [u["package"] for u in data["possibly_unused"]]
        self.assertIn("unused_pkg", unused)
        self.assertIn("requests", unused)
        self.assertNotIn("pytest", unused)  # CLI package excluded

        plat = [w["module"] for w in data["unguarded_platform_imports"]]
        self.assertIn("winreg", plat)
        self.assertNotIn("fcntl", plat)  # safely guarded by try/except ImportError

    def test_env_reports_missing_and_crlf(self):
        with open(os.path.join(self.tmp, "run.sh"), "wb") as f:
            f.write(b"#!/bin/sh\r\necho hi\r\n")
        r = run_cli(["env", "--root", self.tmp, "--json"])
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertIn("run.sh", data["shell_scripts_with_crlf"])
        self.assertIn("unused_pkg", [m["package"] for m in data["missing_in_current_env"]])


if __name__ == "__main__":
    unittest.main()
