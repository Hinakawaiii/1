import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "log_slicer_mcp.py")


class LogSlicerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.log = os.path.join(self.tmp, "build.log")
        tb = (
            'Traceback (most recent call last):\n'
            '  File "/app/main.py", line 10, in handle\n'
            '    run()\n'
            '  File "/venv/lib/python3.12/site-packages/pkg/core.py", line 99, in call\n'
            '    raise ValueError()\n'
            'ValueError: bad id 123\n'
        )
        with open(self.log, "w", encoding="utf-8") as f:
            f.write("INFO startup ok\n")
            for i in range(5):
                f.write(tb.replace("123", str(i)))
            f.write("INFO heartbeat\nERROR connection refused on port 8080\nINFO retry\n")

    def mcp_call(self, name, arguments):
        env = dict(os.environ, PLUGIN_ROOT=ROOT)
        msgs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": name, "arguments": arguments}},
        ]
        p = subprocess.run([sys.executable, "-B", SCRIPT],
                           input="\n".join(json.dumps(m) for m in msgs) + "\n",
                           capture_output=True, text=True, env=env, cwd=self.tmp)
        self.assertEqual(p.returncode, 0, p.stderr)
        resps = [json.loads(l) for l in p.stdout.splitlines() if l.strip()]
        return resps[1]["result"]["content"][0]["text"]

    def test_group_tracebacks_clusters_and_folds_noise(self):
        txt = self.mcp_call("group_tracebacks", {"path": self.log})
        self.assertIn("5 total, 1 unique groups", txt)
        self.assertIn("x5", txt)
        self.assertIn("/app/main.py", txt)
        self.assertIn("folded", txt)

    def test_tail_errors_deduplicates_and_shows_context(self):
        txt = self.mcp_call("tail_errors", {"path": self.log, "context_lines": 1})
        self.assertIn("connection refused", txt)
        self.assertIn("INFO heartbeat", txt)

    def test_log_window_finds_bounded_match(self):
        txt = self.mcp_call("log_window", {"path": self.log, "pattern": "8080", "before": 1, "after": 1})
        self.assertIn("8080", txt)
        self.assertIn("INFO retry", txt)


if __name__ == "__main__":
    unittest.main()
