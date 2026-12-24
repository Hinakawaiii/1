import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "context_diet.py")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import context_diet  # noqa: E402


def run(payload, env=None):
    e = dict(os.environ, **(env or {}))
    p = subprocess.run([sys.executable, SCRIPT], input=json.dumps(payload),
                       capture_output=True, text=True, env=e, cwd=ROOT)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


class ContextDietTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.env = {"PLUGIN_DATA": os.path.join(self.tmp, "data")}
        self.transcript = os.path.join(self.tmp, "transcript.jsonl")
        self.base = {"conversationId": "c1", "artifactDirectoryPath": self.tmp,
                     "transcriptPath": self.transcript}

    def ev(self, event, env=None, **kw):
        return run(dict(self.base, hookEventName=event, **kw), dict(self.env, **(env or {})))

    def tool(self, name, args, env=None):
        return self.ev("PreToolUse", env, toolCall={"id": "x", "name": name, "args": args})

    def file(self, name, size):
        p = os.path.join(self.tmp, name)
        with open(p, "w") as f:
            f.write(("x" * 79 + "\n") * (size // 80))
        return p

    def grow(self, kb):
        with open(self.transcript, "w") as f:
            f.write("y" * (kb * 1024))

    # ---- read clamping ----
    def test_big_file_without_range_is_clamped(self):
        p = self.file("big.txt", 60_000)
        self.assertEqual(self.tool("view_file", {"AbsolutePath": p}),
                         {"overwrite": {"StartLine": 1, "EndLine": 250}})

    def test_small_file_untouched(self):
        p = self.file("small.txt", 2_000)
        self.assertEqual(self.tool("view_file", {"AbsolutePath": p}), {})

    def test_start_only_on_big_file(self):
        p = self.file("big.txt", 60_000)
        self.assertEqual(self.tool("view_file", {"AbsolutePath": p, "StartLine": 100}),
                         {"overwrite": {"StartLine": 100, "EndLine": 349}})

    def test_oversized_explicit_range_clamped_small_range_kept(self):
        p = self.file("big.txt", 60_000)
        self.assertEqual(self.tool("view_file", {"AbsolutePath": p, "StartLine": 1, "EndLine": 800}),
                         {"overwrite": {"EndLine": 500}})
        self.assertEqual(self.tool("view_file", {"AbsolutePath": p, "StartLine": 10, "EndLine": 200}), {})

    def test_skip_ext_missing_and_weird_args(self):
        img = self.file("a.png", 60_000)
        self.assertEqual(self.tool("view_file", {"AbsolutePath": img}), {})
        self.assertEqual(self.tool("view_file", {"AbsolutePath": "/nonexistent/x"}), {})
        p = self.file("big.txt", 60_000)
        self.assertEqual(self.tool("view_file", {"AbsolutePath": p, "StartLine": "3"}), {})

    def test_pass_through_has_no_decision(self):
        out = self.tool("write_to_file", {"TargetFile": "/x"})
        self.assertEqual(out, {})
        p = self.file("big.txt", 60_000)
        self.assertNotIn("decision", self.tool("view_file", {"AbsolutePath": p}))

    def test_aggressive_thresholds(self):
        p = self.file("mid.txt", 20_000)
        self.assertEqual(self.tool("view_file", {"AbsolutePath": p}), {})
        self.assertEqual(self.tool("view_file", {"AbsolutePath": p}, {"CONTEXT_DIET_MODE": "aggressive"}),
                         {"overwrite": {"StartLine": 1, "EndLine": 150}})

    # ---- command rewriting ----
    def test_git_log_limited_only_when_unbounded_and_simple(self):
        cmd = lambda c: self.tool("run_command", {"CommandLine": c})
        self.assertEqual(cmd("git log --oneline"), {"overwrite": {"CommandLine": "git log -n 50 --oneline"}})
        self.assertEqual(cmd("git log -n 5"), {})
        self.assertEqual(cmd("git log -20"), {})
        self.assertEqual(cmd("git log --since=1.week"), {})
        self.assertEqual(cmd("git log | grep fix"), {})      # pipes: never rewrite
        self.assertEqual(cmd("git status"), {})

    def test_pip_quiet(self):
        out = self.tool("run_command", {"CommandLine": "pip install requests"})
        self.assertEqual(out, {"overwrite": {"CommandLine": "pip install -q requests"}})
        self.assertEqual(self.tool("run_command", {"CommandLine": "pip install -q requests"}), {})

    # ---- context monitor ----
    def test_levels_fire_once_each(self):
        self.grow(100)
        self.assertEqual(self.ev("PreInvocation", invocationNum=1), {})
        self.grow(310)
        out = self.ev("PreInvocation", invocationNum=2)
        self.assertEqual(len(out["injectSteps"]), 1)
        self.assertEqual(self.ev("PreInvocation", invocationNum=3), {})  # same level: silent
        self.grow(650)
        out = self.ev("PreInvocation", invocationNum=4)
        txt = out["injectSteps"][0]["systemMessage"]
        self.assertIn("handoff.md", txt["systemMessage"])
        self.assertIn("user_markdown", txt["metadata"])

    def test_skipping_levels_fires_highest_once(self):
        self.grow(950)
        out = self.ev("PreInvocation", invocationNum=1)
        self.assertIn("非常大", out["injectSteps"][0]["systemMessage"]["systemMessage"])
        self.assertEqual(self.ev("PreInvocation", invocationNum=2), {})

    def test_missing_transcript_and_off_mode(self):
        self.assertEqual(self.ev("PreInvocation", invocationNum=1), {})
        self.grow(950)
        self.assertEqual(self.ev("PreInvocation", {"CONTEXT_DIET_MODE": "off"}, invocationNum=1), {})

    # ---- lifecycle ----
    def test_session_start_and_off(self):
        self.assertIn("injectSteps", self.ev("SessionStart"))
        self.assertEqual(self.ev("SessionStart", {"CONTEXT_DIET_MODE": "off"}), {})

    def test_stop_metrics_and_nonblocking(self):
        p = self.file("big.txt", 60_000)
        self.tool("view_file", {"AbsolutePath": p})
        self.tool("run_command", {"CommandLine": "git log"})
        self.grow(320)
        self.ev("PreInvocation", invocationNum=1)
        self.assertEqual(self.ev("Stop"), {})
        with open(os.path.join(self.tmp, "data", "metrics.jsonl")) as f:
            rec = json.loads(f.readline())
        self.assertEqual((rec["clamped_reads"], rec["rewritten_cmds"], rec["level"]), (1, 1, 1))
        self.assertEqual(rec["ctx_kb"], 320)

    def test_fast_path_writes_no_state(self):
        self.tool("grep_search", {"Query": "x"})
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "scratch", ".context_diet_state.json")))

    def test_fail_open(self):
        p = subprocess.run([sys.executable, SCRIPT], input="garbage", capture_output=True, text=True)
        self.assertEqual((p.returncode, json.loads(p.stdout)), (0, {}))


if __name__ == "__main__":
    unittest.main()
