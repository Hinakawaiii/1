import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "smart_test_runner.py")


class SmartTestRunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, "engine"), exist_ok=True)
        os.makedirs(os.path.join(self.tmp, "tests"), exist_ok=True)
        with open(os.path.join(self.tmp, "engine", "__init__.py"), "w") as f:
            f.write("")
        with open(os.path.join(self.tmp, "engine", "core.py"), "w") as f:
            f.write("def add(a, b):\n    return a + b\n")
        with open(os.path.join(self.tmp, "engine", "ocr.py"), "w") as f:
            f.write("from .core import add\ndef run():\n    return add(1, 2)\n")
        with open(os.path.join(self.tmp, "engine", "audio.py"), "w") as f:
            f.write("def beep():\n    return 0\n")
        with open(os.path.join(self.tmp, "tests", "test_ocr.py"), "w") as f:
            f.write("import unittest\nfrom engine.ocr import run\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertEqual(run(), 3)\n")
        with open(os.path.join(self.tmp, "tests", "test_audio.py"), "w") as f:
            f.write("import unittest\nfrom engine.audio import beep\nclass T(unittest.TestCase):\n    def test_fail(self):\n        self.assertEqual(beep(), 1)\n")

    def mcp_exchange(self, messages):
        env = dict(os.environ, PLUGIN_ROOT=ROOT)
        p = subprocess.run([sys.executable, "-B", SCRIPT],
                           input="\n".join(json.dumps(m) for m in messages) + "\n",
                           capture_output=True, text=True, env=env, cwd=self.tmp)
        self.assertEqual(p.returncode, 0, p.stderr)
        return [json.loads(l) for l in p.stdout.splitlines() if l.strip()]

    def test_transitive_import_mapping_and_run_compact(self):
        resps = self.mcp_exchange([
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "affected_tests", "arguments": {"root": self.tmp, "changed_files": ["engine/core.py"]}}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "run_compact_tests", "arguments": {"root": self.tmp, "targets": ["tests/test_ocr.py"], "runner": "unittest"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "run_compact_tests", "arguments": {"root": self.tmp, "targets": ["tests/test_audio.py"], "runner": "unittest"}}},
        ])
        aff_txt = resps[1]["result"]["content"][0]["text"]
        self.assertIn("tests/test_ocr.py", aff_txt)
        self.assertNotIn("tests/test_audio.py", aff_txt)

        pass_txt = resps[2]["result"]["content"][0]["text"]
        self.assertIn("STATUS: PASS", pass_txt)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "engine", "__pycache__")))

        fail_txt = resps[3]["result"]["content"][0]["text"]
        self.assertIn("STATUS: FAIL", fail_txt)
        self.assertIn("AssertionError", fail_txt)

    def test_cli_affected(self):
        p = subprocess.run([sys.executable, "-B", SCRIPT, "affected", "--root", self.tmp, "--files", "engine/audio.py"],
                           capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(p.returncode, 0)
        self.assertIn("tests/test_audio.py", p.stdout)


if __name__ == "__main__":
    unittest.main()
