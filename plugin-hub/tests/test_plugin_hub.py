import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(ROOT)
SCRIPT = os.path.join(ROOT, "scripts", "plugin_hub.py")


def run_cli(args):
    return subprocess.run([sys.executable, "-B", SCRIPT] + args,
                          capture_output=True, text=True, cwd=ROOT)


class PluginHubTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def _make_fake_plugin(self, name, mode="balanced"):
        pdir = os.path.join(self.tmp, name)
        os.makedirs(os.path.join(pdir, "rules"), exist_ok=True)
        os.makedirs(os.path.join(pdir, ".data"), exist_ok=True)
        with open(os.path.join(pdir, "plugin.json"), "w", encoding="utf-8") as f:
            json.dump({"name": name, "version": "0.1.0"}, f)
        with open(os.path.join(pdir, "config.json"), "w", encoding="utf-8") as f:
            json.dump({"mode": mode, "modes": {"off": {}, "balanced": {}, "aggressive": {}, "strict": {}}}, f)
        with open(os.path.join(pdir, "rules", "AGENTS.md"), "w", encoding="utf-8") as f:
            f.write(f"# {name}\n1. Be concise.\n")
        return pdir

    def test_doctor_validates_real_repo_without_modifying(self):
        r = run_cli(["doctor", "--root", REPO_ROOT])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("fast-thinking", r.stdout)
        self.assertIn("quota-guard", r.stdout)
        self.assertIn("context-diet", r.stdout)
        self.assertIn("issues=0", r.stdout)

    def test_profile_dry_run_and_apply(self):
        pdir = self._make_fake_plugin("fast-thinking", mode="balanced")
        dry = run_cli(["profile", "eco", "--root", self.tmp])
        self.assertEqual(dry.returncode, 0)
        self.assertIn("balanced -> aggressive", dry.stdout)
        with open(os.path.join(pdir, "config.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["mode"], "balanced")

        app = run_cli(["profile", "eco", "--root", self.tmp, "--apply"])
        self.assertEqual(app.returncode, 0)
        with open(os.path.join(pdir, "config.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["mode"], "aggressive")

    def test_report_aggregates_json_and_html(self):
        pdir = self._make_fake_plugin("quota-guard")
        with open(os.path.join(pdir, ".data", "metrics.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"ts": 1, "invocations": 4, "blocked_dup": 2}) + "\n")
            f.write(json.dumps({"ts": 2, "invocations": 6, "blocked_dup": 1}) + "\n")

        html_out = os.path.join(self.tmp, "report.html")
        r = run_cli(["report", "--root", self.tmp, "--json", "--html", html_out])
        self.assertEqual(r.returncode, 0)
        rows = json.loads(r.stdout.split("\n", 1)[1])
        self.assertEqual(rows[0]["turns"], 2)
        self.assertEqual(rows[0]["sums"]["blocked_dup"], 3)
        self.assertTrue(os.path.isfile(html_out))
        with open(html_out, encoding="utf-8") as f:
            self.assertIn("quota-guard", f.read())

    def test_sync_copies_without_data_and_leaves_source_intact(self):
        src_p = self._make_fake_plugin("demo-plugin")
        with open(os.path.join(src_p, ".data", "metrics.jsonl"), "w") as f:
            f.write("{}\n")
        dst = os.path.join(self.tmp, "installed")
        r_dry = run_cli(["sync", "--source", self.tmp, "--target", dst])
        self.assertEqual(r_dry.returncode, 0)
        self.assertFalse(os.path.exists(dst))

        r_app = run_cli(["sync", "--source", self.tmp, "--target", dst, "--apply"])
        self.assertEqual(r_app.returncode, 0)
        self.assertTrue(os.path.isfile(os.path.join(dst, "demo-plugin", "plugin.json")))
        self.assertFalse(os.path.exists(os.path.join(dst, "demo-plugin", ".data")))
        self.assertTrue(os.path.isfile(os.path.join(src_p, ".data", "metrics.jsonl")))

    def test_sync_preserves_existing_theme_and_configs(self):
        src_p = self._make_fake_plugin("demo-plugin", mode="balanced")
        with open(os.path.join(src_p, "mcp_config.json"), "w", encoding="utf-8") as f:
            json.dump({"mcpServers": {"demo": {"command": "python3", "args": []}}}, f)

        dst = os.path.join(self.tmp, "installed")
        # Simulate an already-installed theme plugin + user-customized demo-plugin config
        theme_dir = os.path.join(dst, "astral-neko-prism")
        os.makedirs(theme_dir, exist_ok=True)
        with open(os.path.join(theme_dir, "plugin.json"), "w", encoding="utf-8") as f:
            json.dump({"name": "astral-neko-prism"}, f)

        existing_demo = os.path.join(dst, "demo-plugin")
        os.makedirs(existing_demo, exist_ok=True)
        with open(os.path.join(existing_demo, "config.json"), "w", encoding="utf-8") as f:
            json.dump({"mode": "strict"}, f)

        # --skip-existing keeps existing demo-plugin untouched
        r_skip = run_cli(["sync", "--source", self.tmp, "--target", dst, "--skip-existing", "--apply"])
        self.assertEqual(r_skip.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(existing_demo, "mcp_config.json")))

        # Default sync updates files while preserving existing config.json & theme dir
        r_upd = run_cli(["sync", "--source", self.tmp, "--target", dst, "--mcp-python", "python", "--apply"])
        self.assertEqual(r_upd.returncode, 0)
        self.assertTrue(os.path.isfile(os.path.join(theme_dir, "plugin.json")))
        with open(os.path.join(existing_demo, "config.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["mode"], "strict")
        with open(os.path.join(existing_demo, "mcp_config.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["mcpServers"]["demo"]["command"], "python")


if __name__ == "__main__":
    unittest.main()
