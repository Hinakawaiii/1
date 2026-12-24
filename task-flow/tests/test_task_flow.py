import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "task_flow.py")
BUNDLER = os.path.join(ROOT, "integrate", "bundle_into_theme.py")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import task_flow  # noqa: E402


def run(payload, env=None):
    e = dict(os.environ, **(env or {}))
    p = subprocess.run([sys.executable, SCRIPT], input=json.dumps(payload),
                       capture_output=True, text=True, env=e, cwd=ROOT)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def md_of(out):
    return out["injectSteps"][0]["systemMessage"]["metadata"]["user_markdown"]


class TaskFlowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.base = {"conversationId": "c1", "artifactDirectoryPath": self.tmp}
        self.env = {}

    def ev(self, event, env=None, **kw):
        return run(dict(self.base, hookEventName=event, **kw), dict(self.env, **(env or {})))

    def post(self, name, args, cid="t1", error=None, env=None):
        kw = {"toolCall": {"id": cid, "name": name, "args": args}}
        if error:
            kw["error"] = error
        return self.ev("PostToolUse", env, **kw)

    def pre(self, name, args, cid="t1"):
        return self.ev("PreToolUse", toolCall={"id": cid, "name": name, "args": args})

    def inv(self, n, env=None):
        return self.ev("PreInvocation", env, invocationNum=n)

    # ---- rendering ----
    def test_round_table_after_tool_calls(self):
        self.inv(0)
        self.post("run_command", {"CommandLine": "pytest -x"}, "a")
        self.post("view_file", {"AbsolutePath": "/src/a.py", "StartLine": 1, "EndLine": 50}, "b")
        out = self.inv(1)
        md = md_of(out)
        self.assertEqual(out["injectSteps"][0]["systemMessage"]["systemMessage"], "")  # zero model context
        self.assertIn("第 1 轮", md)
        self.assertIn("`pytest -x`", md)
        self.assertIn("`/src/a.py:1-50`", md)
        self.assertIn("累计 2 次调用", md)

    def test_failure_shows_error_and_count(self):
        self.inv(0)
        self.post("run_command", {"CommandLine": "make"}, error="exit status 2")
        md = md_of(self.inv(1))
        self.assertIn("exit status 2", md)
        self.assertIn("❌1", md)

    def test_nothing_rendered_without_calls_or_when_off(self):
        self.inv(0)
        self.assertEqual(self.inv(1), {})
        self.post("run_command", {"CommandLine": "ls"})
        self.assertEqual(self.inv(2, {"TASK_FLOW_MODE": "off"}), {})

    def test_hidden_tools_not_listed_but_plan_and_focus_captured(self):
        self.inv(0)
        self.post("update_steps", {"steps": [{"title": "读代码", "status": "done"},
                                             {"title": "修复", "status": "in_progress"},
                                             {"title": "验证", "status": "pending"}]}, "p")
        self.post("update_focus", {"focus": "修复登录 bug"}, "f")
        self.post("run_command", {"CommandLine": "ls"}, "r")
        md = md_of(self.inv(1))
        self.assertNotIn("update_steps", md)
        self.assertIn("修复登录 bug", md)
        self.assertIn("✅ 读代码 → ▶️ 修复 → ⬜ 验证", md)

    def test_row_cap_and_compact_mode(self):
        self.inv(0)
        for i in range(12):
            self.post("view_file", {"AbsolutePath": f"/f{i}.py"}, f"c{i}")
        self.assertIn("另有 4 个调用", md_of(self.inv(1)))
        self.inv(0)
        for i in range(3):
            self.post("run_command", {"CommandLine": "ls"}, f"d{i}")
        md = md_of(self.inv(1, {"TASK_FLOW_MODE": "compact"}))
        self.assertNotIn("| 工具 |", md)
        self.assertIn("本轮 3 个调用", md)

    def test_second_round_shows_only_that_round(self):
        self.inv(0)
        self.post("run_command", {"CommandLine": "echo first"}, "a")
        self.inv(1)
        self.post("run_command", {"CommandLine": "echo second"}, "b")
        md = md_of(self.inv(2))
        self.assertIn("echo second", md)
        self.assertNotIn("echo first", md)
        self.assertIn("累计 2 次调用", md)

    def test_pre_hook_gives_per_call_duration(self):
        self.inv(0)
        self.pre("run_command", {"CommandLine": "sleep"}, "z")
        self.post("run_command", {"CommandLine": "sleep"}, "z")
        self.assertRegex(md_of(self.inv(1)), r"\| \d+\.\ds \|")

    def test_subagent_roles_and_icon_sets(self):
        self.inv(0)
        self.post("invoke_subagent", {"Subagents": [{"Role": "Code Reviewer"}, {"Role": "Tester"}]})
        md = md_of(self.inv(1, {"TASK_FLOW_ICONS": "neko"}))
        self.assertIn("Code Reviewer, Tester", md)
        self.assertIn("🐱", md)
        self.assertNotIn("✅", md)

    # ---- safety ----
    def test_redaction_and_table_safety(self):
        cfg = task_flow.load_config()
        s = task_flow.summarize("run_command", {"CommandLine": "curl -H 'Authorization: Bearer abcdefgh12345678' x | jq `id`\nnext"}, cfg)
        self.assertNotIn("abcdefgh12345678", s)
        self.assertNotIn("|", s)
        self.assertNotIn("`", s)
        self.assertNotIn("\n", s)
        t = task_flow.summarize("run_command", {"CommandLine": "export GITHUB_TOKEN=ghp_" + "a" * 30}, cfg)
        self.assertNotIn("ghp_" + "a" * 30, t)
        self.assertLessEqual(len(task_flow.summarize("run_command", {"CommandLine": "x" * 500}, cfg)), 60)

    # ---- lifecycle ----
    def test_timeline_file_written_on_stop_and_never_blocks(self):
        self.inv(0)
        self.post("run_command", {"CommandLine": "ls"})
        self.assertEqual(self.ev("Stop"), {})
        with open(os.path.join(self.tmp, "scratch", "task_flow.md"), encoding="utf-8") as f:
            self.assertIn("`ls`", f.read())

    def test_recap_in_verbose_mode(self):
        self.inv(0)
        self.post("run_command", {"CommandLine": "ls"})
        self.inv(1)
        out = self.inv(0, {"TASK_FLOW_MODE": "verbose"})
        self.assertIn("上一回合", md_of(out))
        self.assertEqual(self.inv(0), {})  # detailed mode: no recap

    def test_new_turn_resets_counters(self):
        self.inv(0)
        self.post("run_command", {"CommandLine": "a"})
        self.inv(1)
        self.inv(0)
        self.post("run_command", {"CommandLine": "b"})
        self.assertIn("累计 1 次调用", md_of(self.inv(1)))

    def test_fail_open_and_off_mode_post_is_silent(self):
        p = subprocess.run([sys.executable, SCRIPT], input="garbage", capture_output=True, text=True)
        self.assertEqual((p.returncode, json.loads(p.stdout)), (0, {}))
        self.assertEqual(self.post("run_command", {"CommandLine": "ls"}), {})


class BundlerTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        with open(os.path.join(self.d, "plugin.json"), "w") as f:
            json.dump({"name": "fake-theme"}, f)
        os.makedirs(os.path.join(self.d, "themes"))
        with open(os.path.join(self.d, "themes", "x.json"), "w") as f:
            f.write("{}")

    def snapshot(self):
        out = {}
        for r, _, fs in os.walk(self.d):
            for n in fs:
                p = os.path.join(r, n)
                with open(p, "rb") as fh:
                    out[os.path.relpath(p, self.d)] = fh.read()
        return out

    def hooks(self):
        with open(os.path.join(self.d, "hooks.json"), encoding="utf-8") as f:
            return json.load(f)

    def bundle(self, *args):
        return subprocess.run([sys.executable, BUNDLER, self.d, *args], capture_output=True, text=True)

    def test_dry_run_writes_nothing(self):
        before = self.snapshot()
        r = self.bundle("--dry-run")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(before, self.snapshot())

    def test_bundle_adds_only_new_files_and_rewrites_paths(self):
        before = self.snapshot()
        self.assertEqual(self.bundle().returncode, 0)
        after = self.snapshot()
        for k, v in before.items():  # nothing pre-existing was modified
            self.assertEqual(after[k], v)
        self.assertEqual(sorted(set(after) - set(before)),
                         ["hooks.json", "task-flow/config.json", "task-flow/scripts/task_flow.py"])
        hooks = json.loads(after["hooks.json"])
        cmd = hooks["task-flow"]["PreInvocation"][0]["command"]
        self.assertIn("./task-flow/scripts/task_flow.py", cmd)
        self.assertNotIn(" ./scripts/", cmd)

    def test_bundled_hook_runs_from_plugin_root(self):
        self.bundle()
        cmd = self.hooks()["task-flow"]["PreInvocation"][0]["command"]
        p = subprocess.run(cmd, shell=True, cwd=self.d, capture_output=True, text=True,
                           input=json.dumps({"hookEventName": "PreInvocation", "conversationId": "q",
                                             "artifactDirectoryPath": self.d, "invocationNum": 0}))
        self.assertEqual((p.returncode, json.loads(p.stdout)), (0, {}))

    def test_merges_existing_hooks_and_refuses_clobber(self):
        with open(os.path.join(self.d, "hooks.json"), "w") as f:
            json.dump({"other": {"Stop": []}}, f)
        self.assertEqual(self.bundle().returncode, 0)
        merged = self.hooks()
        self.assertEqual(set(merged), {"other", "task-flow"})
        again = self.bundle()
        self.assertEqual(again.returncode, 1)
        self.assertEqual(self.bundle("--force").returncode, 0)

    def test_full_variant_and_non_plugin_dir(self):
        self.bundle("--full")
        self.assertIn("PreToolUse", self.hooks()["task-flow"])
        r = subprocess.run([sys.executable, BUNDLER, tempfile.mkdtemp()], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main()
