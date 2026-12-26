import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "session_memory.py")


def run_hook(payload, env=None):
    e = dict(os.environ, **(env or {}))
    p = subprocess.run([sys.executable, "-B", SCRIPT], input=json.dumps(payload),
                       capture_output=True, text=True, env=e, cwd=ROOT)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def run_cli(args, env=None):
    e = dict(os.environ, **(env or {}))
    return subprocess.run([sys.executable, "-B", SCRIPT] + args,
                          capture_output=True, text=True, env=e, cwd=ROOT)


class SessionMemoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.ws = os.path.join(self.tmp, "repo")
        os.makedirs(self.ws, exist_ok=True)
        self.env = {"PLUGIN_DATA": os.path.join(self.tmp, "data")}

    def test_handoff_bridged_between_conversations(self):
        art1 = os.path.join(self.tmp, "art1")
        os.makedirs(os.path.join(art1, "scratch"), exist_ok=True)
        with open(os.path.join(art1, "scratch", "handoff.md"), "w", encoding="utf-8") as f:
            f.write("# Handoff\n- Completed auth refactor\n- Next: run integration tests")

        # Conversation 1 stops -> mirrors handoff to PLUGIN_DATA
        out_stop = run_hook({
            "hookEventName": "Stop",
            "conversationId": "conv-1",
            "artifactDirectoryPath": art1,
            "workspacePaths": [self.ws],
        }, self.env)
        self.assertEqual(out_stop, {})

        # Same conversation should not get its own handoff injected
        same = run_hook({
            "hookEventName": "SessionStart",
            "conversationId": "conv-1",
            "artifactDirectoryPath": art1,
            "workspacePaths": [self.ws],
        }, self.env)
        self.assertEqual(same, {})

        # New conversation in same workspace gets bridged handoff
        art2 = os.path.join(self.tmp, "art2")
        out_start = run_hook({
            "hookEventName": "SessionStart",
            "conversationId": "conv-2",
            "artifactDirectoryPath": art2,
            "workspacePaths": [self.ws],
        }, self.env)
        msg = out_start["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("Completed auth refactor", msg)

    def test_remember_list_forget_cli_and_session_start_injection(self):
        r1 = run_cli(["remember", "--workspace", self.ws, "--category", "cmd",
                      "--text", "python3 -B -m unittest"], self.env)
        self.assertEqual(r1.returncode, 0)
        r2 = run_cli(["remember", "--workspace", self.ws, "--category", "pitfall",
                      "--text", "Do not touch legacy/"], self.env)
        self.assertEqual(r2.returncode, 0)

        out = run_hook({
            "hookEventName": "SessionStart",
            "conversationId": "conv-new",
            "workspacePaths": [self.ws],
        }, self.env)
        msg = out["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("python3 -B -m unittest", msg)
        self.assertIn("Do not touch legacy/", msg)

        lst = run_cli(["list", "--workspace", self.ws], self.env)
        self.assertIn("1. [cmd]", lst.stdout)

        fgt = run_cli(["forget", "--workspace", self.ws, "--index", "1"], self.env)
        self.assertEqual(fgt.returncode, 0)
        lst2 = run_cli(["list", "--workspace", self.ws], self.env)
        self.assertNotIn("python3 -B -m unittest", lst2.stdout)

    def test_expired_handoff_ignored(self):
        art1 = os.path.join(self.tmp, "art1")
        os.makedirs(os.path.join(art1, "scratch"), exist_ok=True)
        with open(os.path.join(art1, "scratch", "handoff.md"), "w", encoding="utf-8") as f:
            f.write("old handoff")
        run_hook({
            "hookEventName": "Stop",
            "conversationId": "conv-old",
            "artifactDirectoryPath": art1,
            "workspacePaths": [self.ws],
        }, self.env)

        # Backdate ts to 100 hours ago
        hdir = os.path.join(self.env["PLUGIN_DATA"], "handoffs")
        for fn in os.listdir(hdir):
            if fn.endswith(".json"):
                jp = os.path.join(hdir, fn)
                with open(jp, encoding="utf-8") as f:
                    d = json.load(f)
                d["ts"] = int(time.time()) - 100 * 3600
                with open(jp, "w", encoding="utf-8") as f:
                    json.dump(d, f)

        out = run_hook({
            "hookEventName": "SessionStart",
            "conversationId": "conv-fresh",
            "workspacePaths": [self.ws],
        }, self.env)
        self.assertEqual(out, {})

    def test_off_mode_disables_injection(self):
        run_cli(["remember", "--workspace", self.ws, "--text", "note1"], self.env)
        out = run_hook({
            "hookEventName": "SessionStart",
            "conversationId": "c1",
            "workspacePaths": [self.ws],
        }, dict(self.env, SESSION_MEMORY_MODE="off"))
        self.assertEqual(out, {})


if __name__ == "__main__":
    unittest.main()
