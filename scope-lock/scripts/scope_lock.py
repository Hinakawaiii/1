#!/usr/bin/env python3
"""scope-lock hook entrypoint (stdlib only, fail-open).

Dispatches on `hookEventName`:
  PreInvocation -> on invocationNum==0, detect explicit user no-delete/no-move
                   constraints and capture concise goal anchor; on long turns,
                   inject a single-line anchor nudge if locked.
  PreToolUse    -> enforce read_only_paths / allowed_write_paths on edits, and
                   no_delete / no_move on run_command.
  Stop          -> append metrics if enabled, clear per-turn state.

Pass-through emits `{}`. Never emits `{"decision": "allow"}`.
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

DEFAULTS = {
    "mode": "balanced",
    "modes": {
        "balanced": {
            "path_guard": True,
            "auto_detect_constraints": True,
            "anchor_nudge_at": 10,
            "action": "ask",
        }
    },
    "read_only_paths": [],
    "allowed_write_paths": [],
    "no_delete": False,
    "no_move": False,
    "edit_tools": ["write_to_file", "replace_file_content", "multi_replace_file_content"],
    "command_tool": "run_command",
    "path_keys": ["TargetFile", "AbsolutePath", "Path"],
    "no_delete_phrases": [],
    "no_move_phrases": [],
    "delete_cmd_regex": r"(?i)(?:^|[;&|]\s*|\s)(?:rm|unlink|rmdir|git\s+rm|Remove-Item)\b",
    "move_cmd_regex": r"(?i)(?:^|[;&|]\s*|\s)(?:mv|git\s+mv|Move-Item|Rename-Item)\b",
    "metrics": True,
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    mode = os.environ.get("SCOPE_LOCK_MODE") or cfg.get("mode", "balanced")
    off = {"path_guard": False, "auto_detect_constraints": False, "anchor_nudge_at": 0, "action": "ask"}
    cfg["_m"] = cfg.get("modes", {}).get(mode, off)
    return cfg


def new_turn():
    return {
        "no_delete": False,
        "no_move": False,
        "anchor": "",
        "nudged": False,
        "blocked_scope": 0,
    }


def state_file_path(payload):
    base = payload.get("artifactDirectoryPath") or os.path.join(ROOT, ".data")
    return os.path.join(base, "scratch", ".scope_lock_state.json")


class State:
    def __init__(self, payload):
        self.path = state_file_path(payload)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.cid = payload.get("conversationId", "")

    def __enter__(self):
        self.lock = open(self.path + ".lock", "w")
        if fcntl:
            fcntl.flock(self.lock, fcntl.LOCK_EX)
        try:
            with open(self.path, encoding="utf-8") as f:
                self.all = json.load(f)
        except Exception:
            self.all = {}
        self.cur = self.all.setdefault(self.cid, new_turn())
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


def norm_posix(p):
    return os.path.normpath(os.path.expanduser(p)).replace("\\", "/")


def match_pattern(target_posix, pattern):
    pat = pattern.replace("\\", "/").strip()
    if not pat:
        return False
    low_t = target_posix.lower()
    low_p = pat.lower().rstrip("/")
    if not low_p:
        return False
    base = os.path.basename(low_t)
    if "/" not in low_p:
        if base == low_p:
            return True
        if f"/{low_p}/" in low_t or low_t.startswith(f"{low_p}/"):
            return True
        return False
    if low_t == low_p or low_t.endswith("/" + low_p.lstrip("/")):
        return True
    if f"/{low_p.strip('/')}/" in low_t or low_t.startswith(low_p.lstrip("/") + "/"):
        return True
    return False


def extract_path(args, cfg):
    for k in cfg.get("path_keys", []):
        v = args.get(k)
        if isinstance(v, str) and v.strip():
            return norm_posix(v.strip())
    return ""


def detect_constraints(text, cfg):
    t = text or ""
    low = t.lower()
    nd = any(p.lower() in low for p in cfg.get("no_delete_phrases", [])) or bool(
        re.search(r"(?:不|不要|别|禁止|勿)[^\n。；;]{0,10}删", t)
        or re.search(r"(?i)\b(?:do\s+not|don't|never)\b[^\n.;]{0,30}\bdelete\b", t)
    )
    nm = any(p.lower() in low for p in cfg.get("no_move_phrases", [])) or bool(
        re.search(r"(?:不|不要|别|禁止|勿)[^\n。；;]{0,12}(?:移动|挪动|重命名)", t)
        or re.search(r"(?i)\b(?:do\s+not|don't|never)\b[^\n.;]{0,30}\b(?:move|rename)\b", t)
    )
    return nd, nm


def on_pre_invocation(payload, cfg):
    m = cfg["_m"]
    if not (m.get("path_guard") or m.get("auto_detect_constraints")):
        return {}
    n = int(payload.get("invocationNum", 0) or 0)
    sp = state_file_path(payload)

    if n == 0:
        text = payload.get("lastUserInput") or ""
        nd, nm = detect_constraints(text, cfg) if m.get("auto_detect_constraints") else (False, False)
        has_static = bool(cfg.get("no_delete") or cfg.get("no_move") or cfg.get("read_only_paths") or cfg.get("allowed_write_paths"))
        if not (nd or nm or has_static) and not os.path.isfile(sp):
            return {}
        with State(payload) as st:
            for k, v in new_turn().items():
                st[k] = v
            st["no_delete"] = nd
            st["no_move"] = nm
            st["anchor"] = " ".join(text.split())[:120]
        return {}

    nudge_at = int(m.get("anchor_nudge_at", 0) or 0)
    if not nudge_at or n < nudge_at or not os.path.isfile(sp):
        return {}

    with State(payload) as st:
        has_lock = bool(st.get("no_delete") or st.get("no_move") or cfg.get("read_only_paths") or cfg.get("allowed_write_paths"))
        if not has_lock or st.get("nudged") or not st.get("anchor"):
            return {}
        st["nudged"] = True
        anchor = st["anchor"]
    return {
        "injectSteps": [{
            "systemMessage": {
                "systemMessage": f"[scope-lock] 约束锚点：已到第 {n} 轮，请始终遵守初始约束「{anchor}」，勿改动范围外文件。"
            }
        }]
    }


def on_pre_tool(payload, cfg):
    m = cfg["_m"]
    if not m.get("path_guard"):
        return {}

    call = payload.get("toolCall") or {}
    name = call.get("name", "")
    args = call.get("args") or {}
    action = m.get("action", "ask")
    if action not in ("ask", "deny", "force_ask"):
        action = "ask"

    if name in cfg.get("edit_tools", []):
        ro = cfg.get("read_only_paths") or []
        aw = cfg.get("allowed_write_paths") or []
        if not ro and not aw:
            return {}
        target = extract_path(args, cfg)
        if not target:
            return {}
        # Always allow writing under the conversation artifact directory (e.g. scratch/handoff.md)
        art = payload.get("artifactDirectoryPath")
        if art and target.startswith(norm_posix(art).rstrip("/") + "/"):
            return {}
        for pat in ro:
            if match_pattern(target, pat):
                _bump_blocked(payload)
                return {
                    "decision": action,
                    "reason": f"[scope-lock] `{os.path.basename(target)}` 命中只读保护规则 `{pat}`。",
                }
        if aw and not any(match_pattern(target, pat) for pat in aw):
            _bump_blocked(payload)
            return {
                "decision": action,
                "reason": f"[scope-lock] `{target}` 不在允许写入的白名单路径（allowed_write_paths）内。",
            }
        return {}

    if name == cfg.get("command_tool"):
        cmd = str(args.get("CommandLine", ""))
        sp = state_file_path(payload)
        dyn_nd, dyn_nm = False, False
        if os.path.isfile(sp):
            try:
                with open(sp, encoding="utf-8") as f:
                    st = json.load(f).get(payload.get("conversationId", ""), {})
                dyn_nd = bool(st.get("no_delete"))
                dyn_nm = bool(st.get("no_move"))
            except Exception:
                pass
        no_del = bool(cfg.get("no_delete")) or dyn_nd
        no_mov = bool(cfg.get("no_move")) or dyn_nm
        if no_del and re.search(cfg.get("delete_cmd_regex", ""), cmd):
            _bump_blocked(payload)
            return {
                "decision": action,
                "reason": "[scope-lock] 当前启用了禁删约束（no_delete），检测到删除文件命令，请确认或改用只读/新增方式。",
            }
        if no_mov and re.search(cfg.get("move_cmd_regex", ""), cmd):
            _bump_blocked(payload)
            return {
                "decision": action,
                "reason": "[scope-lock] 当前启用了禁移约束（no_move），检测到移动/重命名文件命令，请确认是否允许。",
            }
        return {}

    return {}


def _bump_blocked(payload):
    try:
        with State(payload) as st:
            st["blocked_scope"] = st.get("blocked_scope", 0) + 1
    except Exception:
        pass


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
    sp = state_file_path(payload)
    blocked = 0
    if os.path.isfile(sp):
        with State(payload) as st:
            blocked = st.get("blocked_scope", 0)
            for k, v in new_turn().items():
                st[k] = v
    if cfg.get("metrics", True) and blocked:
        try:
            append_metric({
                "ts": int(time.time()),
                "conversationId": payload.get("conversationId", ""),
                "blocked_scope": blocked,
            })
        except Exception:
            pass
    return {}


HANDLERS = {
    "PreInvocation": on_pre_invocation,
    "PreToolUse": on_pre_tool,
    "Stop": on_stop,
}


def main():
    try:
        if hasattr(sys.stdin, "reconfigure"):
            sys.stdin.reconfigure(encoding="utf-8", errors="replace")
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        payload = json.load(sys.stdin)
        cfg = load_config()
        h = HANDLERS.get(payload.get("hookEventName"))
        out = h(payload, cfg) if h else {}
    except Exception:
        out = {}
    sys.stdout.write(json.dumps(out))


if __name__ == "__main__":
    main()
