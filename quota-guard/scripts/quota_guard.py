#!/usr/bin/env python3
"""quota-guard hook entrypoint (stdlib only, fail-open).

Dispatches on `hookEventName`:
  SessionStart  -> one-time reminder.
  PreInvocation -> per-turn reset (n==0); soft/hard over-long-turn guard.
  PreToolUse    -> dedupe repeated read-only calls, block failing-command
                   retry loops, block status polling, ask on budget overrun.
  PostToolUse   -> record run_command failures/successes (matcher: run_command).
  Stop          -> append metrics, reset turn counters.

IMPORTANT: for PreToolUse we emit `{}` to pass through. We must NOT emit
{"decision": "allow"}: that would auto-approve the call and bypass the user's
normal permission prompts.

Any exception -> `{}` and exit 0 (never blocks the agent because of a bug).
Counts calls, not tokens: hooks do not receive token usage or tool results.
"""
import hashlib
import json
import os
import sys
import time

try:
    import fcntl
except ImportError:  # non-POSIX: run without locking
    fcntl = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_METRICS_BYTES = 1_000_000

SESSION_HINT = (
    "[quota-guard] 命令失败先诊断再重试；不轮询后台任务；子代理/图片仅在必要时用；"
    "被拦截时按 reason 调整，不要微改参数绕过。"
)
SOFT_TEXT = (
    "[quota-guard] 本回合已 {n} 次模型调用。请汇总进展并优先收口；"
    "剩余工作仍多则向用户说明并确认是否继续。"
)

DEFAULTS = {
    "mode": "balanced",
    "modes": {"balanced": {"dedupe": True, "retry_guard": True, "poll_guard": True,
                           "budgets": True, "soft_invocations": 40, "hard_invocations": 0}},
    "dedupe_tools": {}, "path_keys": [], "ignore_args": [], "max_repeats": 1,
    "mutating_tools": [], "edit_tools": [], "env_change_patterns": [],
    "max_failures": 2, "poll_tools": {}, "budgets": {}, "budget_units": {},
    "metrics": True,
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    mode = os.environ.get("QUOTA_GUARD_MODE") or cfg.get("mode", "balanced")
    off = {"dedupe": False, "retry_guard": False, "poll_guard": False,
           "budgets": False, "soft_invocations": 0, "hard_invocations": 0}
    cfg["_m"] = cfg.get("modes", {}).get(mode, off)
    return cfg


def relevant_tools(cfg):
    s = set(cfg["dedupe_tools"]) | set(cfg["poll_tools"]) | set(cfg["budgets"])
    s |= set(cfg["mutating_tools"]) | set(cfg["edit_tools"])
    return s


# ---------- state (per conversation, file-locked, written only if changed) ----------

def new_turn_state():
    # seen: sig -> {"n": count, "path": normalized path or ""}  (file-scope reads)
    # webseen: sig -> n                                         (web-scope reads)
    return {"seen": {}, "webseen": {}, "fails": {}, "poll": {}, "eepoch": 0,
            "inv": 0, "soft_done": False}


def new_stats():
    return {"blocked_dup": 0, "blocked_retry": 0, "blocked_poll": 0, "asked_budget": 0}


class State:
    """Context manager: lock, load, yield dict for this conversation, save if changed."""

    def __init__(self, payload):
        base = payload.get("artifactDirectoryPath") or os.path.join(ROOT, ".data")
        d = os.path.join(base, "scratch")
        os.makedirs(d, exist_ok=True)
        self.cid = payload.get("conversationId", "")
        self.path = os.path.join(d, ".quota_guard_state.json")

    def __enter__(self):
        self.lock = open(self.path + ".lock", "w")
        if fcntl:
            fcntl.flock(self.lock, fcntl.LOCK_EX)
        try:
            with open(self.path, encoding="utf-8") as f:
                self.all = json.load(f)
        except Exception:
            self.all = {}
        self.cur = self.all.setdefault(
            self.cid, {"turn": new_turn_state(), "budget": {}, "stats": new_stats()})
        self.before = json.dumps(self.all, sort_keys=True)
        return self.cur

    def __exit__(self, *exc):
        try:
            if json.dumps(self.all, sort_keys=True) != self.before:
                tmp = self.path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self.all, f)
                os.replace(tmp, self.path)
        finally:
            if fcntl:
                fcntl.flock(self.lock, fcntl.LOCK_UN)
            self.lock.close()
        return False


def norm_args(call, cfg):
    """Arguments that define a call's identity: drop presentation-only keys
    (toolAction/toolSummary/...) and collapse whitespace in command lines."""
    ignore = set(cfg["ignore_args"])
    out = {}
    for k, v in (call.get("args") or {}).items():
        if k in ignore:
            continue
        if isinstance(v, str) and k == "CommandLine":
            v = " ".join(v.split())
        out[k] = v
    return out


def sig_of(call, cfg):
    blob = json.dumps(norm_args(call, cfg), sort_keys=True, ensure_ascii=False)
    return call.get("name", "") + ":" + hashlib.sha1(blob.encode("utf-8")).hexdigest()[:12]


def path_of(call, cfg):
    args = call.get("args") or {}
    for k in cfg["path_keys"]:
        v = args.get(k)
        if isinstance(v, str) and v:
            return os.path.normpath(v)
    return ""


def affected(entry_path, edited):
    """Does an edit of `edited` possibly change what a read of `entry_path` returned?"""
    if not entry_path or not edited:
        return True  # unknown scope: be conservative (forget the cached read)
    sep = os.sep
    return (entry_path == edited or edited.startswith(entry_path.rstrip(sep) + sep)
            or entry_path.startswith(edited.rstrip(sep) + sep))


def sysmsg(text):
    return {"systemMessage": {"systemMessage": text}}


# ---------- handlers ----------

def on_session_start(payload, cfg):
    m = cfg["_m"]
    if any(m.get(k) for k in ("retry_guard", "poll_guard", "budgets")):
        return {"injectSteps": [sysmsg(SESSION_HINT)]}
    return {}


def on_pre_invocation(payload, cfg):
    m = cfg["_m"]
    n = int(payload.get("invocationNum", 0) or 0)
    hard, soft = m.get("hard_invocations", 0), m.get("soft_invocations", 0)
    if n > 0 and not hard and not soft:
        return {}
    with State(payload) as st:
        if n == 0:
            st["turn"] = new_turn_state()
        t = st["turn"]
        t["inv"] = max(t.get("inv", 0), n)
        if hard and n >= hard:
            return {"injectSteps": [{"errorMessage": {"userMessage":
                    f"quota-guard: 本回合已达 {n} 次模型调用上限（strict 模式），已终止以保护额度。"
                    "可发送“继续”接着做，或调整 config.json。"}}],
                    "terminationBehavior": "terminate"}
        if soft and n >= soft and not t.get("soft_done"):
            t["soft_done"] = True
            return {"injectSteps": [sysmsg(SOFT_TEXT.format(n=n))]}
    return {}


def deny(st, key, reason):
    st["stats"][key] += 1
    return {"decision": "deny", "reason": "[quota-guard] " + reason}


def on_pre_tool(payload, cfg):
    m = cfg["_m"]
    call = payload.get("toolCall") or {}
    name = call.get("name", "")
    if name not in relevant_tools(cfg):
        return {}  # fast path: no lock, no file I/O
    args = call.get("args") or {}
    sig = sig_of(call, cfg)
    with State(payload) as st:
        t = st["turn"]

        # 1) dedupe repeated read-only calls
        scope = cfg["dedupe_tools"].get(name)
        if m.get("dedupe") and scope:
            limit = 1 + int(cfg.get("max_repeats", 1))
            if scope == "files":
                e = t["seen"].get(sig)
                n_seen = e["n"] if e else 0
            else:
                e, n_seen = None, t["webseen"].get(sig, 0)
            if n_seen >= limit:
                return deny(st, "blocked_dup",
                            f"重复读取：`{name}` 以相同参数已调用 {n_seen} 次且期间无修改。"
                            "请复用先前结果；如需不同内容请更改参数（如行区间/关键词）。")
            if scope == "files":
                t["seen"][sig] = {"n": n_seen + 1, "path": path_of(call, cfg)}
            else:
                t["webseen"][sig] = n_seen + 1

        # 2) poll guard
        pt = cfg["poll_tools"].get(name)
        if m.get("poll_guard") and pt and args.get(pt.get("arg")) in pt.get("values", []):
            c = t["poll"].get(name, 0) + 1
            t["poll"][name] = c
            if c > int(pt.get("limit", 3)):
                return deny(st, "blocked_poll",
                            f"轮询：本回合已对 `{name}` 查询状态 {c - 1} 次。后台任务完成时系统会自动通知，请等待或先做别的事。")

        # 3) failing-command retry guard
        if name == "run_command" and m.get("retry_guard"):
            f = t["fails"].get(sig)
            if f and f["epoch"] == t["eepoch"] and f["n"] >= int(cfg.get("max_failures", 2)):
                return deny(st, "blocked_retry",
                            f"重试失败：该命令已失败 {f['n']} 次，且之间没有编辑或环境变更。"
                            "请先阅读错误输出、修复原因或改变命令，再重试。")

        # 4) budgets (ask, never hard-deny). Count units, e.g. one per subagent spawned.
        limit = cfg["budgets"].get(name)
        if m.get("budgets") and limit is not None:
            ukey = cfg["budget_units"].get(name)
            units = len(args[ukey]) if ukey and isinstance(args.get(ukey), list) and args[ukey] else 1
            c = st["budget"].get(name, 0) + units
            st["budget"][name] = c
            if c > int(limit):
                st["stats"]["asked_budget"] += 1
                return {"decision": "ask",
                        "reason": f"[quota-guard] `{name}` 本会话累计 {c} 次，超过预算 {limit}。确认继续？"}

        # allowed: invalidate cached reads that this call may change
        if name in cfg["edit_tools"]:
            t["eepoch"] += 1
            edited = path_of(call, cfg)
            t["seen"] = {k: v for k, v in t["seen"].items() if not affected(v["path"], edited)}
        elif name in cfg["mutating_tools"]:  # run_command etc.: unknown effects
            t["seen"] = {}
            cmd = str(args.get("CommandLine", ""))
            if any(p in cmd for p in cfg["env_change_patterns"]):
                t["eepoch"] += 1
    return {}


def on_post_tool(payload, cfg):
    call = payload.get("toolCall") or {}
    if call.get("name") != "run_command":
        return {}
    sig = sig_of(call, cfg)
    with State(payload) as st:
        t = st["turn"]
        if payload.get("error"):
            f = t["fails"].get(sig)
            if f and f["epoch"] == t["eepoch"]:
                f["n"] += 1
            else:
                t["fails"][sig] = {"n": 1, "epoch": t["eepoch"]}
        else:
            t["fails"].pop(sig, None)
    return {}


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


def on_stop(payload, cfg):
    with State(payload) as st:
        if cfg.get("metrics", True):
            try:
                append_metric(dict(st["stats"], ts=int(time.time()),
                                   conversationId=payload.get("conversationId", ""),
                                   invocations=st["turn"].get("inv", 0) + 1))
            except Exception:
                pass
        st["stats"] = new_stats()
    return {}  # never block stopping


HANDLERS = {
    "SessionStart": on_session_start,
    "PreInvocation": on_pre_invocation,
    "PreToolUse": on_pre_tool,
    "PostToolUse": on_post_tool,
    "Stop": on_stop,
}


def main():
    try:
        payload = json.load(sys.stdin)
        cfg = load_config()
        h = HANDLERS.get(payload.get("hookEventName"))
        out = h(payload, cfg) if h else {}
    except Exception:
        out = {}
    sys.stdout.write(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
