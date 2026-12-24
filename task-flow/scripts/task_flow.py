#!/usr/bin/env python3
"""task-flow hook entrypoint (stdlib only, fail-open).

Renders the agent's task flow as *user-only* markdown: the injected system
message has an empty model-facing text and carries the display in
`metadata.user_markdown`, so it costs the model no context.

Events:
  PreToolUse    (optional, hooks.full.json) -> remember call start time.
  PostToolUse   -> record the call (name, target, ok/fail, duration if known);
                   capture the plan checklist (plan_tool) and focus (focus_tool).
  PreInvocation -> n == 0: reset the turn (optionally recap the previous one);
                   n  > 0: render the previous round's calls + plan + totals.
  Stop          -> append the full turn timeline to scratch/task_flow.md.

Hooks never see tool results or token counts, only call name/args/error.
Any exception -> `{}` and exit 0.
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
MAX_TIMELINE_BYTES = 200_000

DEFAULTS = {
    "mode": "detailed",
    "modes": {"detailed": {"render": "table", "max_rows": 8, "plan": True, "recap": False}},
    "icon_set": "default",
    "icon_sets": {"ascii": {"ok": "[ok]", "fail": "[x]", "read": "R", "write": "W", "run": "$", "web": "@",
                            "agent": "A", "other": "-", "plan_done": "[x]", "plan_doing": "[>]",
                            "plan_todo": "[ ]", "plan_bad": "[!]"}},
    "categories": {}, "summary_keys": {}, "hide_tools": [], "plan_tool": "", "focus_tool": "",
    "summary_max": 60, "error_max": 80, "redact_patterns": [], "timeline_file": True,
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    mode = os.environ.get("TASK_FLOW_MODE") or cfg.get("mode", "detailed")
    cfg["_m"] = cfg.get("modes", {}).get(mode) or {"render": "none", "max_rows": 0, "plan": False, "recap": False}
    iset = os.environ.get("TASK_FLOW_ICONS") or cfg.get("icon_set", "default")
    sets = cfg.get("icon_sets", {})
    cfg["_icons"] = sets.get(iset) or sets.get("default") or sets.get("ascii") or {}
    return cfg


# ---------- state ----------

def new_turn():
    t = time.time()
    return {"n": 0, "t_turn": t, "t_prev": t, "calls": [], "pending": {}, "steps": [], "focus": "",
            "total": 0, "fail": 0}


class State:
    def __init__(self, payload):
        base = payload.get("artifactDirectoryPath") or os.path.join(ROOT, ".data")
        self.dir = os.path.join(base, "scratch")
        os.makedirs(self.dir, exist_ok=True)
        self.cid = payload.get("conversationId", "")
        self.path = os.path.join(self.dir, ".task_flow_state.json")

    def __enter__(self):
        self.lock = open(self.path + ".lock", "w")
        if fcntl:
            fcntl.flock(self.lock, fcntl.LOCK_EX)
        try:
            with open(self.path, encoding="utf-8") as f:
                self.all = json.load(f)
        except Exception:
            self.all = {}
        self.cur = self.all.setdefault(self.cid, {"turn": new_turn(), "last": None})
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


# ---------- formatting ----------

def redact(s, cfg):
    for p in cfg.get("redact_patterns", []):
        try:
            s = re.sub(p, "[REDACTED]", s)
        except re.error:
            pass
    return s


def clean(s, limit, cfg):
    """One line, markdown-table safe, redacted, truncated."""
    s = redact(" ".join(str(s).split()), cfg).replace("|", "¦").replace("`", "'")
    return s if len(s) <= limit else s[: max(limit - 1, 1)] + "…"


def summarize(name, args, cfg):
    args = args or {}
    key = cfg.get("summary_keys", {}).get(name)
    v = args.get(key) if key else None
    if v is None:  # generic fallback: first non-empty string argument
        v = next((x for x in args.values() if isinstance(x, str) and x), "")
    if isinstance(v, list):
        parts = []
        for x in v:
            parts.append(x.get("Role") or x.get("TypeName") or "" if isinstance(x, dict) else str(x))
        v = ", ".join(p for p in parts if p)
    s = str(v)
    if name == "view_file" and args.get("StartLine") is not None:
        s += f":{args.get('StartLine')}-{args.get('EndLine', '')}"
    return clean(s, int(cfg.get("summary_max", 60)), cfg)


def category(name, cfg):
    for cat, names in cfg.get("categories", {}).items():
        if name in names:
            return cat
    return "other"


def fmt_secs(s):
    s = max(float(s), 0)
    if s < 10:
        return f"{s:.1f}s"
    if s < 90:
        return f"{int(round(s))}s"
    return f"{int(s // 60)}m{int(s % 60):02d}s"


def plan_line(steps, icons):
    names = {"done": "plan_done", "in_progress": "plan_doing", "failed": "plan_bad", "skipped": "plan_done"}
    parts = []
    for st in steps[:10]:
        if not isinstance(st, dict):
            continue
        icon = icons.get(names.get(st.get("status"), "plan_todo"), "")
        parts.append(f"{icon} {clean(st.get('title', ''), 24, {})}")
    more = f" …(+{len(steps) - 10})" if len(steps) > 10 else ""
    return " → ".join(parts) + more if parts else ""


def render_round(turn, rows, round_secs, cfg):
    m, icons = cfg["_m"], cfg["_icons"]
    total, fail = turn["total"], turn["fail"]
    elapsed = fmt_secs(time.time() - turn["t_turn"])
    head = (f"**▸ 第 {turn['n']} 轮** · 本轮 {fmt_secs(round_secs)} · 累计 {total} 次调用"
            + (f"（{icons.get('fail', 'x')}{fail}）" if fail else "") + f" · 总用时 {elapsed}")
    lines = [head]
    if turn.get("focus"):
        lines.append(f"> 当前：{clean(turn['focus'], 80, cfg)}")
    if m["render"] == "line":
        counts = {}
        for c in rows:
            counts[c["cat"]] = counts.get(c["cat"], 0) + 1
        mix = " ".join(f"{icons.get(k, '')}{v}" for k, v in counts.items())
        bad = sum(1 for c in rows if not c["ok"])
        lines.append(f"本轮 {len(rows)} 个调用：{mix}" + (f" · {icons.get('fail', 'x')}{bad}" if bad else ""))
    else:
        lines += ["", "| | 工具 | 对象 | 耗时 / 错误 |", "|---|---|---|---|"]
        shown = rows[: m["max_rows"]]
        for c in shown:
            st = icons.get("ok" if c["ok"] else "fail", "")
            extra = fmt_secs(c["dur"]) if c.get("dur") is not None else ""
            if not c["ok"]:
                extra = (extra + " · " if extra else "") + (c.get("err") or "失败")
            lines.append(f"| {st} {icons.get(c['cat'], '')} | {c['name']} | `{c['sum']}` | {extra} |")
        if len(rows) > len(shown):
            lines.append(f"| | … | 另有 {len(rows) - len(shown)} 个调用 | |")
    if m.get("plan") and turn.get("steps"):
        pl = plan_line(turn["steps"], icons)
        if pl:
            lines += ["", "计划　" + pl]
    return "\n".join(lines)


def inject(md):
    return {"injectSteps": [{"systemMessage": {"systemMessage": "", "metadata": {"user_markdown": md}}}]}


# ---------- handlers ----------

def on_pre_tool(payload, cfg):
    call = payload.get("toolCall") or {}
    cid = call.get("id")
    if not cid:
        return {}
    with State(payload) as st:
        st["turn"]["pending"][cid] = time.time()
    return {}


def on_post_tool(payload, cfg):
    call = payload.get("toolCall") or {}
    name, args = call.get("name", ""), call.get("args") or {}
    with State(payload) as st:
        t = st["turn"]
        if name and name == cfg.get("plan_tool") and isinstance(args.get("steps"), list):
            t["steps"] = args["steps"]
        if name and name == cfg.get("focus_tool") and isinstance(args.get("focus"), str):
            t["focus"] = args["focus"]
        if name in cfg.get("hide_tools", []):
            return {}
        t0 = t["pending"].pop(call.get("id"), None)
        err = payload.get("error")
        t["total"] += 1
        t["fail"] += 1 if err else 0
        t["calls"].append({
            "round": t["n"], "name": name, "cat": category(name, cfg),
            "sum": summarize(name, args, cfg), "ok": not err,
            "err": clean(err, int(cfg.get("error_max", 80)), cfg) if err else "",
            "dur": round(time.time() - t0, 2) if t0 else None,
        })
    return {}


def turn_summary(t):
    return {"rounds": t["n"] + 1, "calls": t["total"], "fail": t["fail"],
            "secs": round(time.time() - t["t_turn"], 1)}


def on_pre_invocation(payload, cfg):
    m = cfg["_m"]
    n = int(payload.get("invocationNum", 0) or 0)
    with State(payload) as st:
        t = st["turn"]
        if n == 0:
            if t["total"] or t["n"]:
                st["last"] = turn_summary(t)
            last = st["last"]
            st["turn"] = new_turn()
            if m.get("recap") and last and m["render"] != "none":
                return inject(f"↩︎ 上一回合：{last['rounds']} 轮 · {last['calls']} 次调用"
                              + (f" · {last['fail']} 失败" if last["fail"] else "") + f" · {fmt_secs(last['secs'])}")
            return {}
        now = time.time()
        round_secs = now - t["t_prev"]
        t["t_prev"] = now
        t["n"] = n
        if m["render"] == "none":
            return {}
        rows = [c for c in t["calls"] if c["round"] == n - 1]
        if not rows:
            return {}
        return inject(render_round(t, rows, round_secs, cfg))


def append_timeline(payload, cfg, t):
    p = os.path.join(os.path.join(payload.get("artifactDirectoryPath") or os.path.join(ROOT, ".data"), "scratch"),
                     "task_flow.md")
    try:
        if os.path.getsize(p) > MAX_TIMELINE_BYTES:
            os.replace(p, p + ".1")
    except OSError:
        pass
    icons = cfg["_icons"]
    s = turn_summary(t)
    out = [f"\n## {time.strftime('%Y-%m-%d %H:%M:%S')} · {s['rounds']} 轮 · {s['calls']} 次调用"
           f" · {s['fail']} 失败 · {fmt_secs(s['secs'])}\n"]
    if t.get("steps"):
        out.append("计划：" + plan_line(t["steps"], icons) + "\n")
    out += ["| 轮 | | 工具 | 对象 | 耗时 | 错误 |", "|---|---|---|---|---|---|"]
    for c in t["calls"]:
        d = fmt_secs(c["dur"]) if c.get("dur") is not None else ""
        out.append(f"| {c['round']} | {icons.get('ok' if c['ok'] else 'fail', '')} | {c['name']} "
                   f"| `{c['sum']}` | {d} | {c.get('err', '')} |")
    with open(p, "a", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


def on_stop(payload, cfg):
    with State(payload) as st:
        t = st["turn"]
        if cfg.get("timeline_file", True) and t["calls"]:
            try:
                append_timeline(payload, cfg, t)
            except Exception:
                pass
        if t["total"] or t["n"]:
            st["last"] = turn_summary(t)
        st["turn"] = new_turn()
    return {}  # never block stopping


HANDLERS = {
    "PreToolUse": on_pre_tool,
    "PostToolUse": on_post_tool,
    "PreInvocation": on_pre_invocation,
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
