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
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SESSION_HINT = (
    "[fast-thinking] 按任务难度分配思考量：简单任务直接作答或动手；"
    "先做一次简短规划再执行，不在每步前重复推演；互不依赖的工具调用放在同一轮并行发出；"
    "能用一条命令验证的事不靠长推理猜测。复杂/高风险任务仍需充分推理，不得跳过安全确认与测试。"
)
TRIVIAL_HINT = (
    "[fast-thinking] 本回合判定为简单请求：请直接给出结论或直接执行，无需长篇方案对比或多步规划。"
)
ACTION_HINT = (
    "[fast-thinking] 本回合为明确的执行类请求：简短规划后立即动手，独立的读取/搜索请并行发出。"
)
NUDGE_TEXT = (
    "[fast-thinking] 收敛提示：本回合已进行 {n} 次模型调用。请停止继续发散探索，"
    "基于已有信息推进到可交付结果；仍不确定的部分明确标注为未验证，再决定是否还需最少量的补充调用。"
)


def load_config():
    cfg = {
        "mode": "balanced",
        "modes": {"balanced": {"session_hint": True, "turn_hint": True, "nudge_at": [8, 16]}},
        "trivial_max_chars": 60,
        "complex_keywords": [],
        "action_keywords": [],
        "metrics": True,
    }
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    mode = os.environ.get("FAST_THINKING_MODE") or cfg.get("mode", "balanced")
    cfg["_mode"] = cfg.get("modes", {}).get(mode) or {
        "session_hint": False, "turn_hint": False, "nudge_at": []}
    return cfg


def classify(text, cfg):
    """Return 'trivial' | 'action' | 'complex' | 'normal'. Conservative: when
    unsure, return 'normal' (no hint) so quality is never traded for speed."""
    t = (text or "").strip().lower()
    if not t:
        return "normal"
    if any(k.lower() in t for k in cfg.get("complex_keywords", [])):
        return "complex"
    if len(t) > 400 or "```" in t or t.count("\n") > 8:
        return "complex"
    if any(k.lower() in t for k in cfg.get("action_keywords", [])):
        return "action"
    if len(t) <= cfg.get("trivial_max_chars", 60):
        return "trivial"
    return "normal"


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


def write_state(payload, state):
    try:
        with open(state_path(payload), "w", encoding="utf-8") as f:
            json.dump(state, f)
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
    state = read_state(payload)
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
    thresholds = sorted(mode.get("nudge_at", []))
    if cur.get("complexity") == "complex":
        thresholds = thresholds[-1:]
    for th in thresholds:
        if n >= th and th not in cur["nudged"]:
            cur["nudged"].append(th)
            steps.append(sysmsg(NUDGE_TEXT.format(n=n)))
            break  # at most one nudge per call
    write_state(payload, state)
    return {"injectSteps": steps} if steps else {}


def handle_stop(payload, cfg):
    cid = payload.get("conversationId", "")
    state = read_state(payload)
    cur = state.pop(cid, None)
    if cur and cfg.get("metrics", True):
        data_dir = os.environ.get("PLUGIN_DATA") or os.path.join(ROOT, ".data")
        try:
            os.makedirs(data_dir, exist_ok=True)
            rec = {
                "ts": int(time.time()),
                "conversationId": cid,
                "invocations": cur.get("max_inv", 0) + 1,
                "nudges": len(cur.get("nudged", [])),
                "complexity": cur.get("complexity"),
                "seconds": round(time.time() - cur.get("t0", time.time()), 1),
            }
            with open(os.path.join(data_dir, "metrics.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except Exception:
            pass
        write_state(payload, state)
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
