#!/usr/bin/env python3
"""fast-thinking hook entrypoint (stdlib only, fail-open).

Dispatches on `hookEventName`:
  SessionStart  -> inject the one-time fast-mode directive.
  PreInvocation -> turn-level effort hint (invocationNum == 0) and
                   idempotent convergence nudges at invocation thresholds.
  Stop          -> append per-turn metrics, reset turn state.

Output is strictly {"injectSteps": [...]} (or {} when nothing to say) because
the host parses hook output with a strict schema. Any error -> print {} and
exit 0 so the hook can never block the agent.
"""
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_METRICS_BYTES = 1_000_000

SESSION_HINT = (
    "[fast-thinking] 按难度分配思考量：简单任务直接做；先简短规划再执行，不逐步重复推演；"
    "互不依赖的工具调用同轮并行；能一条命令验证的不靠长推理。复杂/高风险任务照常充分推理。"
)
TRIVIAL_HINT = "[fast-thinking] 简单请求：直接给结论或执行，无需长篇方案对比。"
ACTION_HINT = "[fast-thinking] 明确的执行请求：简短规划后立即动手，独立的读取/搜索并行发出。"
NUDGE_TEXT = (
    "[fast-thinking] 收敛提示：本回合已 {n} 次模型调用。停止发散，基于现有信息推进到可交付结果；"
    "不确定处标注为未验证。"
)

# A bare reply like "继续" / "ok" depends on earlier context, so it must never be
# treated as a trivial standalone question.
CONTINUATION = {
    "继续", "好", "好的", "可以", "嗯", "行", "是", "是的", "对", "开始", "执行", "确认", "同意",
    "ok", "okay", "yes", "y", "go", "go on", "continue", "proceed", "sure", "do it", "next", "继续吧",
}

DEFAULTS = {
    "mode": "balanced",
    "modes": {"balanced": {"session_hint": True, "turn_hint": True, "nudge_at": [8, 16]}},
    "trivial_max_chars": 60,
    "complex_keywords": [], "action_keywords": [], "metrics": True,
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    mode = os.environ.get("FAST_THINKING_MODE") or cfg.get("mode", "balanced")
    cfg["_mode"] = cfg.get("modes", {}).get(mode) or {
        "session_hint": False, "turn_hint": False, "nudge_at": []}
    return cfg


def keyword_regex(words):
    """ASCII keywords match on word boundaries (so 'add' != 'address',
    'run' != 'prune'); CJK keywords match as substrings."""
    parts = []
    for w in words:
        w = w.lower()
        e = re.escape(w)
        parts.append(r"\b" + e + r"\b" if w.isascii() else e)
    return re.compile("|".join(parts)) if parts else None


def classify(text, cfg):
    """Return 'trivial' | 'action' | 'complex' | 'normal'. Conservative: when
    unsure, return 'normal' (no hint) so quality is never traded for speed."""
    t = (text or "").strip().lower()
    if not t:
        return "normal"
    if t.strip(" .!?。！？~，,") in CONTINUATION:
        return "normal"
    cx = keyword_regex(cfg.get("complex_keywords", []))
    if (cx and cx.search(t)) or len(t) > 400 or "```" in t or t.count("\n") > 8:
        return "complex"
    ac = keyword_regex(cfg.get("action_keywords", []))
    if ac and ac.search(t):
        return "action"
    if len(t) <= cfg.get("trivial_max_chars", 60):
        return "trivial"
    return "normal"


# ---------- state (written only when changed) ----------

def state_path(payload):
    base = payload.get("artifactDirectoryPath") or os.path.join(ROOT, ".data")
    d = os.path.join(base, "scratch")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, ".fast_think_state.json")


def read_state(payload):
    try:
        with open(state_path(payload), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def write_state(payload, state, before):
    if json.dumps(state, sort_keys=True) == before:
        return
    try:
        p = state_path(payload)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(p + ".tmp", p)
    except Exception:
        pass


def sysmsg(text):
    return {"systemMessage": {"systemMessage": text}}


def handle_session_start(payload, cfg):
    if cfg["_mode"].get("session_hint"):
        return {"injectSteps": [sysmsg(SESSION_HINT)]}
    return {}


def handle_pre_invocation(payload, cfg):
    mode = cfg["_mode"]
    cid = payload.get("conversationId", "")
    n = int(payload.get("invocationNum", 0) or 0)
    thresholds = sorted(mode.get("nudge_at", []))
    # Fast path (skip state I/O): only valid when metrics are off, because the
    # per-turn invocation count for metrics is tracked in this state.
    if n > 0 and not cfg.get("metrics", True) and (not thresholds or n < thresholds[0]):
        return {}
    state = read_state(payload)
    before = json.dumps(state, sort_keys=True)
    steps = []

    if n == 0:
        kind = classify(payload.get("lastUserInput", ""), cfg)
        state[cid] = {"complexity": kind, "nudged": [], "max_inv": 0, "t0": time.time()}
        if mode.get("turn_hint"):
            if kind == "trivial":
                steps.append(sysmsg(TRIVIAL_HINT))
            elif kind == "action":
                steps.append(sysmsg(ACTION_HINT))
    cur = state.setdefault(cid, {"complexity": "normal", "nudged": [], "max_inv": 0, "t0": time.time()})
    cur["max_inv"] = max(cur.get("max_inv", 0), n)

    # Convergence nudges: once per threshold per turn. Skipped for complex tasks
    # until the final threshold so hard problems are not cut short.
    if cur.get("complexity") == "complex":
        thresholds = thresholds[-1:]
    for th in thresholds:
        if n >= th and th not in cur["nudged"]:
            cur["nudged"].append(th)
            steps.append(sysmsg(NUDGE_TEXT.format(n=n)))
            break  # at most one nudge per call
    write_state(payload, state, before)
    return {"injectSteps": steps} if steps else {}


def append_metric(rec):
    data_dir = os.environ.get("PLUGIN_DATA") or os.path.join(ROOT, ".data")
    os.makedirs(data_dir, exist_ok=True)
    p = os.path.join(data_dir, "metrics.jsonl")
    try:
        if os.path.getsize(p) > MAX_METRICS_BYTES:  # single-generation rotation
            os.replace(p, p + ".1")
    except OSError:
        pass
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def handle_stop(payload, cfg):
    cid = payload.get("conversationId", "")
    state = read_state(payload)
    before = json.dumps(state, sort_keys=True)
    cur = state.pop(cid, None)
    if cur and cfg.get("metrics", True):
        try:
            append_metric({
                "ts": int(time.time()),
                "conversationId": cid,
                "invocations": cur.get("max_inv", 0) + 1,
                "nudges": len(cur.get("nudged", [])),
                "complexity": cur.get("complexity"),
                "seconds": round(time.time() - cur.get("t0", time.time()), 1),
            })
        except Exception:
            pass
    write_state(payload, state, before)
    return {}  # never block stopping


HANDLERS = {
    "SessionStart": handle_session_start,
    "PreInvocation": handle_pre_invocation,
    "Stop": handle_stop,
}


def main():
    try:
        payload = json.load(sys.stdin)
        cfg = load_config()
        handler = HANDLERS.get(payload.get("hookEventName"))
        out = handler(payload, cfg) if handler else {}
    except Exception:
        out = {}
    sys.stdout.write(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
