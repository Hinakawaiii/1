import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(ROOT)
SCRIPT = os.path.join(ROOT, "scripts", "theme_studio.py")


def run_cli(args):
    return subprocess.run([sys.executable, "-B", SCRIPT] + args,
                          capture_output=True, text=True, cwd=ROOT)


class ThemeStudioTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def _fixture_root(self):
        if os.path.isdir(os.path.join(REPO_ROOT, "themes")):
            return REPO_ROOT, "astral-neko-night.json"
        fx = os.path.join(self.tmp, "fixture_repo")
        os.makedirs(os.path.join(fx, "themes"), exist_ok=True)
        os.makedirs(os.path.join(fx, "assets"), exist_ok=True)
        with open(os.path.join(fx, "themes", "demo-night.json"), "w", encoding="utf-8") as f:
            json.dump({
                "id": "demo-night",
                "mode": "dark",
                "seeds": {
                    "background": "#0E101E",
                    "foreground": "#ECEEFF",
                    "primary": "#A59EFF",
                    "primaryForeground": "#0E101E",
                    "card": "#15182B",
                    "link": "#7CD8FF",
                    "success": "#6ADBA8",
                    "warning": "#F5C469",
                    "error": "#F584A8",
                },
                "syntax": {
                    "comment": "#9CA6D6",
                    "keyword": "#C4B5FD",
                    "string": "#86EFAC",
                    "number": "#FDBA74",
                },
            }, f)
        with open(os.path.join(fx, "assets", "bg.svg"), "w", encoding="utf-8") as f:
            f.write(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
                '<style>@keyframes p{to{opacity:1}}@media (prefers-reduced-motion: reduce){*{animation:none}}</style>'
                '<circle cx="5" cy="5" r="2" fill="#A59EFF"/></svg>\n'
            )
        return fx, "demo-night.json"

    def test_audit_real_astral_neko_prism_themes_and_svgs(self):
        target_root, fname = self._fixture_root()
        r1 = run_cli(["contrast", "--root", target_root])
        self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
        self.assertIn(f"{fname} [PASS]", r1.stdout)

        r2 = run_cli(["audit-svg", "--root", target_root])
        self.assertEqual(r2.returncode, 0, r2.stdout + r2.stderr)
        self.assertIn("0 issues", r2.stdout)

    def test_contrast_catches_low_contrast_theme(self):
        tdir = os.path.join(self.tmp, "themes")
        os.makedirs(tdir)
        with open(os.path.join(tdir, "bad.json"), "w", encoding="utf-8") as f:
            json.dump({
                "id": "bad",
                "mode": "dark",
                "seeds": {
                    "background": "#101010",
                    "foreground": "#202020",
                    "primary": "#A59EFF",
                    "primaryForeground": "#101010",
                    "card": "#141414",
                    "link": "#7CD8FF",
                    "success": "#6ADBA8",
                    "warning": "#F5C469",
                    "error": "#F584A8",
                },
                "syntax": {},
            }, f)
        r = run_cli(["contrast", "--root", self.tmp])
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL", r.stdout)

    def test_derive_and_package(self):
        target_root, fname = self._fixture_root()
        theme_id = os.path.splitext(fname)[0]
        src_theme = os.path.join(target_root, "themes", fname)
        r = run_cli(["derive", "--theme", src_theme, "--out-root", self.tmp, "--apply"])
        self.assertEqual(r.returncode, 0)
        cli_p = os.path.join(self.tmp, "cli-themes", f"{theme_id}.json")
        ide_p = os.path.join(self.tmp, "ide-themes", f"{theme_id}-color-theme.json")
        self.assertTrue(os.path.isfile(cli_p))
        self.assertTrue(os.path.isfile(ide_p))

        # Add a fake plugin.json + zip package
        with open(os.path.join(self.tmp, "plugin.json"), "w") as f:
            json.dump({"name": "demo"}, f)
        zpath = os.path.join(self.tmp, "out.zip")
        rp = run_cli(["package", "--root", self.tmp, "--out", zpath])
        self.assertEqual(rp.returncode, 0)
        with zipfile.ZipFile(zpath) as zf:
            names = set(zf.namelist())
            self.assertIn(f"cli-themes/{theme_id}.json", names)
            self.assertIn(f"ide-themes/{theme_id}-color-theme.json", names)


if __name__ == "__main__":
    unittest.main()
