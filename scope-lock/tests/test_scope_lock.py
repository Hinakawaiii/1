import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "scope_lock.py")


def run(payload, env=None):
    e = dict(os.environ, **(env or {}))
    p = subprocess.run([sys.executable, "-B", SCRIPT], input=json.dumps(payload),
                       capture_output=True, text=True, env=e, cwd=ROOT)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


class ScopeLockTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.env = {"PLUGIN_DATA": os.path.join(self.tmp, "data")}
        self.base = {"conversationId": "c1", "artifactDirectoryPath": self.tmp}

    def ev(self, event, env=None, **kw):
        return run(dict(self.base, hookEventName=event, **kw), dict(self.env, **(env or {})))

    def tool(self, name, args, env=None):
        return self.ev("PreToolUse", env, toolCall={"id": "t1", "name": name, "args": args})

    def test_auto_detect_no_delete_no_move_from_prompt(self):
        self.ev("PreInvocation", invocationNum=0, lastUserInput="查看库中已有插件，但不删除或移动库中文件")
        self.assertEqual(self.tool("run_command", {"CommandLine": "rm old.txt"}).get("decision"), "ask")
        self.assertEqual(self.tool("run_command", {"CommandLine": "mv a.py b.py"}).get("decision"), "ask")
        self.assertEqual(self.tool("run_command", {"CommandLine": "git mv a.py b.py"}, {"SCOPE_LOCK_MODE": "strict"}).get("decision"), "deny")
        self.assertEqual(self.tool("run_command", {"CommandLine": "ls -la"}), {})

    def test_anchor_nudge_fires_once_when_locked(self):
        self.ev("PreInvocation", invocationNum=0, lastUserInput="请不要删除现有文件")
        self.assertEqual(self.ev("PreInvocation", invocationNum=5), {})
        out10 = self.ev("PreInvocation", invocationNum=10)
        self.assertIn("约束锚点", out10["injectSteps"][0]["systemMessage"]["systemMessage"])
        self.assertEqual(self.ev("PreInvocation", invocationNum=11), {})

    def test_unlocked_turn_creates_no_state_and_passes_through(self):
        self.ev("PreInvocation", invocationNum=0, lastUserInput="写个新函数")
        self.assertEqual(self.tool("run_command", {"CommandLine": "rm -f tmp.log"}), {})
        self.assertEqual(self.ev("PreInvocation", invocationNum=12), {})

    def test_path_matching_logic(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import scope_lock
        self.assertTrue(scope_lock.match_pattern("/repo/package-lock.json", "package-lock.json"))
        self.assertTrue(scope_lock.match_pattern("/repo/.github/workflows/ci.yml", ".github/workflows"))
        self.assertFalse(scope_lock.match_pattern("/repo/src/app.py", ".github/workflows"))


if __name__ == "__main__":
    unittest.main()
