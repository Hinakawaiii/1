import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "git_hygiene.py")


def run(payload, env=None):
    e = dict(os.environ, **(env or {}))
    p = subprocess.run([sys.executable, "-B", SCRIPT], input=json.dumps(payload),
                       capture_output=True, text=True, env=e, cwd=ROOT)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


class GitHygieneTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(self.repo, ".git"), exist_ok=True)
        with open(os.path.join(self.repo, ".git", "HEAD"), "w", encoding="utf-8") as f:
            f.write("ref: refs/heads/main\n")
        self.env = {"PLUGIN_DATA": os.path.join(self.tmp, "data")}
        self.base = {"conversationId": "c1", "artifactDirectoryPath": self.tmp, "cwd": self.repo}

    def tool(self, cmd, env=None):
        return run(
            dict(self.base, hookEventName="PreToolUse",
                 toolCall={"id": "t1", "name": "run_command", "args": {"CommandLine": cmd}}),
            dict(self.env, **(env or {})),
        )

    def test_non_git_command_passes_through(self):
        self.assertEqual(self.tool("pytest -q"), {})

    def test_no_verify_guard(self):
        self.assertEqual(self.tool("git commit -m 'msg' --no-verify").get("decision"), "ask")
        self.assertEqual(self.tool("git commit -n -m 'msg'", {"GIT_HYGIENE_MODE": "strict"}).get("decision"), "deny")
        self.assertEqual(self.tool("git commit -m 'msg'"), {})

    def test_explicit_dirty_artifact_staging_denied(self):
        self.assertEqual(self.tool("git add foo/.data/metrics.jsonl").get("decision"), "deny")
        self.assertEqual(self.tool("git add pkg/__pycache__/a.pyc").get("decision"), "deny")
        self.assertEqual(self.tool("git add src/app.py"), {})

    def test_broad_add_warns_only_when_unignored_dirty_dirs_exist(self):
        self.assertEqual(self.tool("git add ."), {})
        os.makedirs(os.path.join(self.repo, "__pycache__"))
        self.assertEqual(self.tool("git add .").get("decision"), "ask")
        with open(os.path.join(self.repo, ".gitignore"), "w", encoding="utf-8") as f:
            f.write("__pycache__/\n")
        self.assertEqual(self.tool("git add ."), {})

    def test_protected_branch_commit_in_strict_mode(self):
        self.assertEqual(self.tool("git commit -m 'ok'"), {})
        self.assertEqual(self.tool("git commit -m 'ok'", {"GIT_HYGIENE_MODE": "strict"}).get("decision"), "ask")

        with open(os.path.join(self.repo, ".git", "HEAD"), "w", encoding="utf-8") as f:
            f.write("ref: refs/heads/feat/demo\n")
        self.assertEqual(self.tool("git commit -m 'ok'", {"GIT_HYGIENE_MODE": "strict"}), {})

    def test_stop_logs_metrics_on_trigger(self):
        self.tool("git add pkg/.data/a.json")
        self.assertEqual(run(dict(self.base, hookEventName="Stop"), self.env), {})
        mp = os.path.join(self.env["PLUGIN_DATA"], "metrics.jsonl")
        with open(mp, encoding="utf-8") as f:
            rec = json.loads(f.readline())
        self.assertEqual(rec["blocked_artifact"], 1)


if __name__ == "__main__":
    unittest.main()
