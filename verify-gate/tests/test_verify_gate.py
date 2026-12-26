import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "verify_gate.py")


def run(payload, env=None):
    e = dict(os.environ, **(env or {}))
    p = subprocess.run([sys.executable, "-B", SCRIPT], input=json.dumps(payload),
                       capture_output=True, text=True, env=e, cwd=ROOT)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


class VerifyGateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.env = {"PLUGIN_DATA": os.path.join(self.tmp, "data")}
        self.base = {"conversationId": "c1", "artifactDirectoryPath": self.tmp}

    def ev(self, event, env=None, **kw):
        return run(dict(self.base, hookEventName=event, **kw), dict(self.env, **(env or {})))

    def post_edit(self, name, path, error=None):
        kw = {"toolCall": {"id": "t1", "name": name, "args": {"TargetFile": path}}}
        if error:
            kw["error"] = error
        return self.ev("PostToolUse", **kw)

    def post_cmd(self, cmd, error=None):
        kw = {"toolCall": {"id": "t2", "name": "run_command", "args": {"CommandLine": cmd}}}
        if error:
            kw["error"] = error
        return self.ev("PostToolUse", **kw)

    def write_file(self, name, content):
        p = os.path.join(self.tmp, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)
        return p

    def test_unverified_code_edit_triggers_stop_continue_once(self):
        self.ev("PreInvocation", invocationNum=0)
        p = self.write_file("app.py", "def ok():\n    return 1\n")
        self.post_edit("write_to_file", p)

        s1 = self.ev("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False)
        self.assertEqual(s1.get("decision"), "continue")

        # Never loops when continuationActive is True or on second stop attempt
        s2 = self.ev("Stop", terminationReason="NO_TOOL_CALL", continuationActive=True)
        self.assertEqual(s2, {})
        s3 = self.ev("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False)
        self.assertEqual(s3, {})

    def test_verify_command_clears_dirty_state(self):
        self.ev("PreInvocation", invocationNum=0)
        p = self.write_file("app.py", "x = 1\n")
        self.post_edit("replace_file_content", p)
        self.post_cmd("python3 -m pytest -q")
        self.assertEqual(self.ev("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False), {})

    def test_failed_verify_command_does_not_clear_dirty_state(self):
        self.ev("PreInvocation", invocationNum=0)
        p = self.write_file("app.py", "x = 1\n")
        self.post_edit("replace_file_content", p)
        self.post_cmd("pytest -q", error="exit status 1")
        s = self.ev("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False)
        self.assertEqual(s.get("decision"), "continue")

    def test_syntax_error_injected_on_next_pre_invocation_without_pycache(self):
        self.ev("PreInvocation", invocationNum=0)
        p = self.write_file("bad.py", "def broken(:\n    pass\n")
        self.post_edit("write_to_file", p)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "__pycache__")))

        out = self.ev("PreInvocation", invocationNum=1)
        msgs = out.get("injectSteps", [])
        self.assertEqual(len(msgs), 1)
        self.assertIn("bad.py", msgs[0]["systemMessage"]["systemMessage"])

        # Only injected once
        self.assertEqual(self.ev("PreInvocation", invocationNum=2), {})

    def test_json_syntax_error_detected(self):
        self.ev("PreInvocation", invocationNum=0)
        p = self.write_file("cfg.json", '{"a": }')
        self.post_edit("write_to_file", p)
        out = self.ev("PreInvocation", invocationNum=1)
        self.assertIn("cfg.json", out["injectSteps"][0]["systemMessage"]["systemMessage"])

    def test_markdown_and_canceled_turns_never_blocked(self):
        self.ev("PreInvocation", invocationNum=0)
        doc = self.write_file("README.md", "# hello\n")
        self.post_edit("write_to_file", doc)
        self.assertEqual(self.ev("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False), {})

        code = self.write_file("x.py", "x = 1\n")
        self.post_edit("write_to_file", code)
        self.assertEqual(self.ev("Stop", terminationReason="USER_CANCELED", continuationActive=False), {})

    def test_off_mode_no_gate(self):
        env = {"VERIFY_GATE_MODE": "off"}
        self.ev("PreInvocation", env, invocationNum=0)
        p = self.write_file("bad.py", "def broken(:\n")
        self.post_edit("write_to_file", p)
        self.assertEqual(self.ev("Stop", env, terminationReason="NO_TOOL_CALL", continuationActive=False), {})


if __name__ == "__main__":
    unittest.main()
