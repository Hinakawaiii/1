#!/usr/bin/env python3
"""context-diet hook entrypoint (stdlib only, fail-open).

Dispatches on `hookEventName`:
  SessionStart  -> one-time hint (don't echo context in reasoning/replies).
  PreInvocation -> context-growth monitor: estimate context size from the
                   transcript file size, nudge once per threshold level.
  PreToolUse    -> shrink what enters the context:
                     * view_file on a big file with no/oversized range ->
                       rewrite the range (host tells the model args were rewritten);
                     * known-noisy simple commands (git log, pip install) -> add
                       a limiting flag.
  Stop          -> append metrics, reset counters.

PreToolUse emits either {} (pass-through) or {"overwrite": {...}}. Never
{"decision": "allow"}, which would auto-approve and bypass permission prompts.

Any exception -> `{}` and exit 0. Sizes are estimates (bytes / bytes_per_token),
because hooks get neither token counts nor tool results.
"""
import json
import os
import re
import sys
import time

try:
    import fcntl
except ImportError:
    fcntl = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_METRICS_BYTES = 1_000_000

SESSION_HINT = (
    "[context-diet] 保持上下文精简：思考和回复中不要复述已有内容或大段引用代码/日志，只引用必要的行；"
    "读文件用行区间或 grep，命令输出用 head/tail/grep 限制；工具调用若被改写范围，按提示分页读取。"
)
LEVEL_TEXT = {
    1: "[context-diet] 上下文已增长到约 {k}k tokens（估算）。此后避免整文件读取和大段输出，回复保持简短。",
    2: "[context-diet] 上下文约 {k}k tokens（估算），已较大。请在当前子任务完成后，把目标、已完成项、"
       "关键文件/决策、下一步写入 {handoff}，并建议用户用该摘要开启新会话。",
    3: "[context-diet] 上下文约 {k}k tokens（估算），非常大。请尽快收尾：立即写好交接摘要到 {handoff}，"
       "并建议用户新开会话继续；不要再做大范围探索。",
}

DEFAULTS = {
    "mode": "balanced",
    "modes": {"balanced": {"clamp_reads": True, "rewrite_commands": True, "monitor": True,
                           "session_hint": True, "read_bytes": 30000, "head_lines": 250,
                           "max_range": 500, "monitor_kb": [300, 600, 900]}},
    "read_tool": "view_file", "skip_ext": [], "command_tool": "run_command",
    "shell_meta": "|;&<>`$()", "command_rewrites": [], "bytes_per_token": 4, "metrics": True,
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    mode = os.environ.get("CONTEXT_DIET_MODE") or cfg.get("mode", "balanced")
    cfg["_m"] = cfg.get("modes", {}).get(mode) or {}
    return cfg


# ---------- state ----------

def new_conv():
    return {"level": 0, "ctx_kb": 0, "clamped_reads": 0, "rewritten_cmds": 0}


class State:
    """Lock, load, yield this conversation's dict, save atomically only if changed."""

    def __init__(self, payload):
        base = payload.get("artifactDirectoryPath") or os.path.join(ROOT, ".data")
        d = os.path.join(base, "scratch")
        os.makedirs(d, exist_ok=True)
        self.cid = payload.get("conversationId", "")
        self.path = os.path.join(d, ".context_diet_state.json")

    def __enter__(self):
        self.lock = open(self.path + ".lock", "w")
        if fcntl:
            fcntl.flock(self.lock, fcntl.LOCK_EX)
        try:
            with open(self.path, encoding="utf-8") as f:
                self.all = json.load(f)
        except Exception:
            self.all = {}
        self.cur = self.all.setdefault(self.cid, new_conv())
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


def sysmsg(text, user_md=None):
    inner = {"systemMessage": text}
    if user_md:
        inner["metadata"] = {"user_markdown": user_md}
    return {"systemMessage": inner}


def handoff_path(payload):
    base = payload.get("artifactDirectoryPath") or ROOT
    return os.path.join(base, "scratch", "handoff.md")


# ---------- context monitor ----------

def context_kb(payload):
    p = payload.get("transcriptPath")
    try:
        return os.path.getsize(p) // 1024 if p else 0
    except OSError:
        return 0


def on_pre_invocation(payload, cfg):
    m = cfg["_m"]
    if not m.get("monitor"):
        return {}
    kb = context_kb(payload)
    if not kb:
        return {}
    levels = sorted(m.get("monitor_kb", []))
    level = sum(1 for t in levels if kb >= t)
    with State(payload) as st:
        st["ctx_kb"] = kb
        if level <= st["level"]:
            if level < st["level"]:  # context shrank (new transcript / compaction)
                st["level"] = level
            return {}
        st["level"] = level
    k = kb * 1024 // int(cfg.get("bytes_per_token", 4)) // 1000
    text = LEVEL_TEXT[min(level, 3)].format(k=k, handoff=handoff_path(payload))
    md = f"ℹ️ **context-diet**：上下文约 {k}k tokens（估算），级别 {level}/{len(levels)}。" if level >= 2 else None
    return {"injectSteps": [sysmsg(text, md)]}


# ---------- input shrinking ----------

def as_int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def clamp_read(args, m, cfg):
    """Return an `overwrite` dict for a view_file call, or None to leave it alone."""
    p = args.get("AbsolutePath")
    if not isinstance(p, str) or not p:
        return None
    if os.path.splitext(p)[1].lower() in cfg.get("skip_ext", []):
        return None
    try:
        p = os.path.expanduser(p)
        if not os.path.isfile(p):
            return None
        size = os.path.getsize(p)
    except OSError:
        return None
    s, e = as_int(args.get("StartLine")), as_int(args.get("EndLine"))
    if ("StartLine" in args and s is None) or ("EndLine" in args and e is None):
        return None  # unexpected types: don't guess
    head, rng, big = int(m.get("head_lines", 250)), int(m.get("max_range", 500)), int(m.get("read_bytes", 30000))
    start = s or 1
    if e is None:
        if size > big:
            return {"StartLine": start, "EndLine": start + head - 1}
        return None
    if e - start + 1 > rng:
        return {"EndLine": start + rng - 1}
    return None


def rewrite_command(cmd, cfg):
    """Insert a limiting flag into known-noisy *simple* commands. Returns new cmd or None."""
    if any(c in cmd for c in cfg.get("shell_meta", "")):
        return None
    for r in cfg.get("command_rewrites", []):
        if re.search(r["match"], cmd) and not (r.get("unless") and re.search(r["unless"], cmd)):
            i = cmd.find(r["insert_after"])
            if i < 0:
                continue
            j = i + len(r["insert_after"])
            return cmd[:j] + r["insert"] + cmd[j:]
    return None


def on_pre_tool(payload, cfg):
    m = cfg["_m"]
    call = payload.get("toolCall") or {}
    name, args = call.get("name", ""), call.get("args") or {}
    if name == cfg.get("read_tool") and m.get("clamp_reads"):
        ow = clamp_read(args, m, cfg)
        key = "clamped_reads"
    elif name == cfg.get("command_tool") and m.get("rewrite_commands"):
        new = rewrite_command(str(args.get("CommandLine", "")), cfg)
        ow = {"CommandLine": new} if new else None
        key = "rewritten_cmds"
    else:
        return {}  # fast path: no lock, no file I/O
    if not ow:
        return {}
    with State(payload) as st:
        st[key] += 1
    return {"overwrite": ow}


# ---------- lifecycle ----------

def on_session_start(payload, cfg):
    return {"injectSteps": [sysmsg(SESSION_HINT)]} if cfg["_m"].get("session_hint") else {}


def append_metric(rec):
    data_dir = os.environ.get("PLUGIN_DATA") or os.path.join(ROOT, ".data")
    os.makedirs(data_dir, exist_ok=True)
    p = os.path.join(data_dir, "metrics.jsonl")
    try:
        if os.path.getsize(p) > MAX_METRICS_BYTES:
            os.replace(p, p + ".1")
    except OSError:
        pass
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def on_stop(payload, cfg):
    with State(payload) as st:
        if cfg.get("metrics", True):
            try:
                append_metric({"ts": int(time.time()), "conversationId": payload.get("conversationId", ""),
                               "ctx_kb": context_kb(payload) or st["ctx_kb"], "level": st["level"],
                               "clamped_reads": st["clamped_reads"], "rewritten_cmds": st["rewritten_cmds"]})
            except Exception:
                pass
        st["clamped_reads"] = st["rewritten_cmds"] = 0
    return {}  # never block stopping


HANDLERS = {
    "SessionStart": on_session_start,
    "PreInvocation": on_pre_invocation,
    "PreToolUse": on_pre_tool,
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
