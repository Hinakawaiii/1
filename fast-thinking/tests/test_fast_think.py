import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "fast_think.py")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import fast_think  # noqa: E402


def run(payload, env=None):
    e = dict(os.environ, **(env or {}))
    p = subprocess.run([sys.executable, SCRIPT], input=json.dumps(payload),
                       capture_output=True, text=True, env=e, cwd=ROOT)
    assert p.returncode == 0
    return json.loads(p.stdout)


class FastThinkTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.env = {"PLUGIN_DATA": os.path.join(self.tmp, "data")}
        self.base = {"conversationId": "c1", "artifactDirectoryPath": self.tmp}

    def pre(self, n, text="hi"):
        return run(dict(self.base, hookEventName="PreInvocation", invocationNum=n,
                        lastUserInput=text), self.env)

    def test_classify(self):
        cfg = fast_think.load_config()
        self.assertEqual(fast_think.classify("你好", cfg), "trivial")
        self.assertEqual(fast_think.classify("请重构整个模块的架构", cfg), "complex")
        self.assertEqual(fast_think.classify("fix the typo in README", cfg), "action")
        self.assertEqual(fast_think.classify("", cfg), "normal")

    def test_continuation_is_never_trivial(self):
        cfg = fast_think.load_config()
        for w in ("继续", "ok", "Continue!", "好的。", "go on"):
            self.assertEqual(fast_think.classify(w, cfg), "normal", w)

    def test_ascii_keywords_use_word_boundaries(self):
        cfg = fast_think.load_config()
        long_tail = " the many concerns raised in the long review thread today, thanks"
        # 'add' inside 'address', 'run' inside 'prune', 'design' inside 'designer' must not match
        self.assertEqual(fast_think.classify("please address" + long_tail, cfg), "normal")
        self.assertEqual(fast_think.classify("please prune" + long_tail, cfg), "normal")
        self.assertEqual(fast_think.classify("the designer said" + long_tail, cfg), "normal")
        self.assertEqual(fast_think.classify("please add a flag" + long_tail, cfg), "action")

    def test_state_not_rewritten_when_unchanged(self):
        sp = os.path.join(self.tmp, "scratch", ".fast_think_state.json")
        self.pre(0)
        self.pre(1)
        m1 = os.stat(sp).st_mtime_ns
        self.pre(1)  # same invocation number again: nothing changes
        self.assertEqual(os.stat(sp).st_mtime_ns, m1)

    def test_invocation_count_accurate_below_first_threshold(self):
        self.pre(0)
        for i in (1, 2, 3):
            self.pre(i)
        self.ev_stop()
        with open(os.path.join(self.tmp, "data", "metrics.jsonl")) as f:
            self.assertEqual(json.loads(f.readline())["invocations"], 4)

    def test_metrics_rotate(self):
        d = os.path.join(self.tmp, "data")
        os.makedirs(d)
        with open(os.path.join(d, "metrics.jsonl"), "w") as f:
            f.write("x" * 1_100_000)
        self.pre(0)
        self.ev_stop()
        self.assertTrue(os.path.exists(os.path.join(d, "metrics.jsonl.1")))

    def ev_stop(self):
        return run(dict(self.base, hookEventName="Stop"), self.env)

    def test_session_start(self):
        out = run(dict(self.base, hookEventName="SessionStart"), self.env)
        self.assertIn("injectSteps", out)

    def test_nudge_idempotent(self):
        self.pre(0, "解释一下这段代码的大致作用，顺便说说它的优缺点吧，谢谢")
        self.assertEqual(self.pre(7), {})
        first = self.pre(8)
        self.assertEqual(len(first["injectSteps"]), 1)
        self.assertEqual(self.pre(9), {})  # same threshold not repeated
        self.assertEqual(len(self.pre(16)["injectSteps"]), 1)

    def test_complex_skips_early_nudge(self):
        self.pre(0, "排查并发竞态的根因")
        self.assertEqual(self.pre(8), {})
        self.assertEqual(len(self.pre(16)["injectSteps"]), 1)

    def test_turn_reset(self):
        self.pre(0, "解释一下这段代码的大致作用，顺便说说它的优缺点吧，谢谢")
        self.pre(8)
        self.pre(0, "解释一下这段代码的大致作用，顺便说说它的优缺点吧，谢谢")
        self.assertEqual(len(self.pre(8)["injectSteps"]), 1)

    def test_stop_writes_metrics_and_never_blocks(self):
        self.pre(0)
        self.pre(3)
        out = run(dict(self.base, hookEventName="Stop"), self.env)
        self.assertEqual(out, {})
        with open(os.path.join(self.tmp, "data", "metrics.jsonl")) as f:
            rec = json.loads(f.readline())
        self.assertEqual(rec["invocations"], 4)

    def test_fail_open(self):
        p = subprocess.run([sys.executable, SCRIPT], input="not json",
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout), {})

    def test_off_mode(self):
        env = dict(self.env, FAST_THINKING_MODE="off")
        out = run(dict(self.base, hookEventName="PreInvocation", invocationNum=0,
                       lastUserInput="hi"), env)
        self.assertEqual(out, {})


if __name__ == "__main__":
    unittest.main()
