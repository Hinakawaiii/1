import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "quota_guard.py")


def run(payload, env=None):
    e = dict(os.environ, **(env or {}))
    p = subprocess.run([sys.executable, SCRIPT], input=json.dumps(payload),
                       capture_output=True, text=True, env=e, cwd=ROOT)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


class QuotaGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.env = {"PLUGIN_DATA": os.path.join(self.tmp, "data")}
        self.base = {"conversationId": "c1", "artifactDirectoryPath": self.tmp}

    def ev(self, event, **kw):
        return run(dict(self.base, hookEventName=event, **kw), self.env)

    def tool(self, name, args, event="PreToolUse", **kw):
        return self.ev(event, toolCall={"id": "x", "name": name, "args": args}, **kw)

    def turn(self):
        self.ev("PreInvocation", invocationNum=0)

    def test_dedupe_blocks_third_identical_read(self):
        self.turn()
        a = {"AbsolutePath": "/a.py"}
        self.assertEqual(self.tool("view_file", a), {})
        self.assertEqual(self.tool("view_file", a), {})  # one repeat allowed
        out = self.tool("view_file", a)
        self.assertEqual(out["decision"], "deny")

    def test_different_args_not_blocked(self):
        self.turn()
        for i in range(5):
            self.assertEqual(self.tool("view_file", {"AbsolutePath": "/a.py", "StartLine": i}), {})

    def test_edit_resets_dedupe(self):
        self.turn()
        a = {"AbsolutePath": "/a.py"}
        self.tool("view_file", a)
        self.tool("view_file", a)
        self.tool("replace_file_content", {"TargetFile": "/a.py"})
        self.assertEqual(self.tool("view_file", a), {})

    def test_web_dedupe_not_reset_by_edit(self):
        self.turn()
        q = {"queries": ["x"]}
        self.tool("google_search", q)
        self.tool("google_search", q)
        self.tool("replace_file_content", {"TargetFile": "/a.py"})
        self.assertEqual(self.tool("google_search", q)["decision"], "deny")

    def test_passthrough_never_emits_allow(self):
        self.turn()
        self.assertNotIn("decision", self.tool("run_command", {"CommandLine": "ls"}))

    def test_retry_guard(self):
        self.turn()
        c = {"CommandLine": "pytest -x"}
        for _ in range(2):
            self.assertEqual(self.tool("run_command", c), {})
            self.tool("run_command", c, event="PostToolUse", error="exit status 1")
        self.assertEqual(self.tool("run_command", c)["decision"], "deny")
        # editing a file lifts the block
        self.tool("write_to_file", {"TargetFile": "/a.py"})
        self.assertEqual(self.tool("run_command", c), {})

    def test_env_change_lifts_retry_block(self):
        self.turn()
        c = {"CommandLine": "pytest"}
        for _ in range(2):
            self.tool("run_command", c)
            self.tool("run_command", c, event="PostToolUse", error="exit status 1")
        self.assertEqual(self.tool("run_command", c)["decision"], "deny")
        self.tool("run_command", {"CommandLine": "pip install foo"})
        self.assertEqual(self.tool("run_command", c), {})

    def test_success_clears_failures(self):
        self.turn()
        c = {"CommandLine": "pytest"}
        self.tool("run_command", c)
        self.tool("run_command", c, event="PostToolUse", error="exit status 1")
        self.tool("run_command", c)
        self.tool("run_command", c, event="PostToolUse")
        self.assertEqual(self.tool("run_command", c), {})

    def test_poll_guard_only_status(self):
        self.turn()
        for _ in range(3):
            self.assertEqual(self.tool("manage_task", {"Action": "status", "TaskId": "t"}), {})
        self.assertEqual(self.tool("manage_task", {"Action": "status", "TaskId": "t"})["decision"], "deny")
        self.assertEqual(self.tool("manage_task", {"Action": "kill", "TaskId": "t"}), {})

    def test_budget_asks(self):
        for _ in range(6):
            self.assertEqual(self.tool("invoke_subagent", {}), {})
        self.assertEqual(self.tool("invoke_subagent", {})["decision"], "ask")

    def test_soft_notice_once_and_hard_terminate(self):
        self.assertEqual(self.ev("PreInvocation", invocationNum=39), {})
        self.assertEqual(len(self.ev("PreInvocation", invocationNum=40)["injectSteps"]), 1)
        self.assertEqual(self.ev("PreInvocation", invocationNum=41), {})
        out = run(dict(self.base, hookEventName="PreInvocation", invocationNum=80),
                  dict(self.env, QUOTA_GUARD_MODE="strict"))
        self.assertEqual(out["terminationBehavior"], "terminate")

    def test_off_mode(self):
        env = dict(self.env, QUOTA_GUARD_MODE="off")
        a = dict(self.base, hookEventName="PreToolUse",
                 toolCall={"name": "view_file", "args": {"p": 1}})
        for _ in range(5):
            self.assertEqual(run(a, env), {})

    def test_stop_metrics_and_nonblocking(self):
        self.turn()
        a = {"AbsolutePath": "/a.py"}
        for _ in range(3):
            self.tool("view_file", a)
        self.assertEqual(self.ev("Stop"), {})
        with open(os.path.join(self.tmp, "data", "metrics.jsonl")) as f:
            rec = json.loads(f.readline())
        self.assertEqual(rec["blocked_dup"], 1)

    def test_fail_open(self):
        p = subprocess.run([sys.executable, SCRIPT], input="garbage",
                           capture_output=True, text=True)
        self.assertEqual((p.returncode, json.loads(p.stdout)), (0, {}))

    def test_presentation_args_ignored(self):
        # toolAction/toolSummary differ on every real call; must not defeat dedupe.
        self.turn()
        for i in range(2):
            self.tool("view_file", {"AbsolutePath": "/a.py", "toolAction": f"a{i}", "toolSummary": f"s{i}"})
        out = self.tool("view_file", {"AbsolutePath": "/a.py", "toolAction": "zzz", "toolSummary": "q"})
        self.assertEqual(out["decision"], "deny")

    def test_edit_only_invalidates_affected_paths(self):
        self.turn()
        a, b = {"AbsolutePath": "/src/a.py"}, {"AbsolutePath": "/src/b.py"}
        for _ in range(2):
            self.tool("view_file", a)
            self.tool("view_file", b)
        self.tool("replace_file_content", {"TargetFile": "/src/a.py"})
        self.assertEqual(self.tool("view_file", a), {})            # a was edited: allowed again
        self.assertEqual(self.tool("view_file", b)["decision"], "deny")  # b untouched: still blocked

    def test_edit_invalidates_directory_search(self):
        self.turn()
        g = {"SearchPath": "/src", "Query": "foo"}
        for _ in range(2):
            self.tool("grep_search", g)
        self.tool("write_to_file", {"TargetFile": "/src/new.py"})
        self.assertEqual(self.tool("grep_search", g), {})

    def test_run_command_invalidates_all_reads(self):
        self.turn()
        a = {"AbsolutePath": "/a.py"}
        for _ in range(2):
            self.tool("view_file", a)
        self.tool("run_command", {"CommandLine": "sed -i s/a/b/ /a.py"})
        self.assertEqual(self.tool("view_file", a), {})

    def test_subagent_budget_counts_units(self):
        self.assertEqual(self.tool("invoke_subagent", {"Subagents": [{}] * 6}), {})
        self.assertEqual(self.tool("invoke_subagent", {"Subagents": [{}]})["decision"], "ask")

    def test_command_whitespace_normalized_for_retry(self):
        self.turn()
        for c in ("pytest  -x", "pytest -x"):
            self.tool("run_command", {"CommandLine": c})
            self.tool("run_command", {"CommandLine": c}, event="PostToolUse", error="e")
        self.assertEqual(self.tool("run_command", {"CommandLine": "pytest   -x"})["decision"], "deny")

    def test_irrelevant_tool_fast_path_writes_no_state(self):
        self.tool("update_focus", {"focus": "x"})
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "scratch", ".quota_guard_state.json")))

    def test_unchanged_state_not_rewritten(self):
        self.turn()
        sp = os.path.join(self.tmp, "scratch", ".quota_guard_state.json")
        self.ev("PreInvocation", invocationNum=1)  # no soft/hard threshold hit, fast path
        m1 = os.stat(sp).st_mtime_ns
        self.tool("manage_task", {"Action": "kill", "TaskId": "t"})  # relevant, no state change
        self.assertEqual(os.stat(sp).st_mtime_ns, m1)

    def test_metrics_rotate(self):
        d = os.path.join(self.tmp, "data")
        os.makedirs(d)
        with open(os.path.join(d, "metrics.jsonl"), "w") as f:
            f.write("x" * 1_100_000)
        self.turn()
        self.ev("Stop")
        self.assertTrue(os.path.exists(os.path.join(d, "metrics.jsonl.1")))
        self.assertLess(os.path.getsize(os.path.join(d, "metrics.jsonl")), 1000)


if __name__ == "__main__":
    unittest.main()
