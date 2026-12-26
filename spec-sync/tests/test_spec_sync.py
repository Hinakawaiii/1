import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "spec_sync.py")


def run_cli(args):
    return subprocess.run([sys.executable, "-B", SCRIPT] + args,
                          capture_output=True, text=True, cwd=ROOT)


class SpecSyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, "docs", "plans"), exist_ok=True)
        os.makedirs(os.path.join(self.tmp, "tools"), exist_ok=True)

        with open(os.path.join(self.tmp, "tools", "cli.py"), "w", encoding="utf-8") as f:
            f.write(
                "import argparse\n"
                "p = argparse.ArgumentParser()\n"
                "p.add_argument('--root', default='.')\n"
                "p.add_argument('--dry-run', action='store_true')\n"
            )
        with open(os.path.join(self.tmp, "README.md"), "w", encoding="utf-8") as f:
            f.write(
                "# Demo\n"
                "See [plan](docs/plans/m1.md) and [missing](docs/nope.md).\n"
                "Run `python3 tools/cli.py --root . --legacy-flag`\n"
            )
        with open(os.path.join(self.tmp, "docs", "plans", "m1.md"), "w", encoding="utf-8") as f:
            f.write("- [x] Step 1\n- [ ] Step 2\n")

    def test_links_detects_broken_relative_target(self):
        r = run_cli(["links", "--root", self.tmp, "--json"])
        self.assertEqual(r.returncode, 0)
        data = json.loads(r.stdout)
        self.assertEqual(len(data["broken_links"]), 1)
        self.assertEqual(data["broken_links"][0]["target"], "docs/nope.md")

    def test_cli_drift_detects_stale_flag(self):
        r = run_cli(["cli-drift", "--root", self.tmp, "--json"])
        self.assertEqual(r.returncode, 0)
        data = json.loads(r.stdout)
        self.assertEqual(len(data["drifts"]), 1)
        self.assertEqual(data["drifts"][0]["unknown_flag"], "--legacy-flag")

    def test_plans_summary(self):
        r = run_cli(["plans", "--root", self.tmp, "--json"])
        self.assertEqual(r.returncode, 0)
        data = json.loads(r.stdout)
        self.assertEqual(data["plans"][0]["done"], 1)
        self.assertEqual(data["plans"][0]["total"], 2)


if __name__ == "__main__":
    unittest.main()
