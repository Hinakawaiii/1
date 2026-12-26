#!/usr/bin/env python3
"""safety-guard hook entrypoint (stdlib only, fail-open).

Dispatches on `hookEventName`:
  SessionStart -> one-time security reminder.
  PreToolUse   -> block extreme destructive commands & hardcoded secret writes,
                  force_ask on irreversible commands/sensitive edits,
                  ask (or deny in strict) on sensitive credential file reads.
  Stop         -> append per-turn stats, reset counters.

IMPORTANT: Pass-through emits `{}`. Never emit `{"decision": "allow"}`, which
would auto-approve calls and bypass the user's normal permission prompts.
Any unexpected error emits `{}` and exits 0.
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
    "[safety-guard] 已启用安全护栏：不读写/落盘明文密钥；高危或不可逆命令会触发二次确认；"
    "若被拦截请按 reason 调整，勿尝试绕过。"
)

DEFAULTS = {
    "mode": "balanced",
    "modes": {
        "balanced": {
            "session_hint": True,
            "destructive_cmd": True,
            "sensitive_files": True,
            "secret_scan": True,
            "sensitive_read_action": "ask",
        }
    },
    "command_tool": "run_command",
    "read_tools": ["view_file"],
    "edit_tools": ["write_to_file", "replace_file_content", "multi_replace_file_content"],
    "path_keys": ["AbsolutePath", "TargetFile", "Path"],
    "deny_cmd_patterns": [],
    "force_ask_cmd_patterns": [],
    "sensitive_file_names": [],
    "sensitive_file_exts": [],
    "sensitive_path_markers": [],
    "safe_template_suffixes": [".example", ".sample", ".template", ".dist"],
    "secret_patterns": [],
    "placeholder_markers": [],
    "metrics": True,
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    mode = os.environ.get("SAFETY_GUARD_MODE") or cfg.get("mode", "balanced")
    off = {
        "session_hint": False,
        "destructive_cmd": False,
        "sensitive_files": False,
        "secret_scan": False,
        "sensitive_read_action": "ask",
    }
    cfg["_m"] = cfg.get("modes", {}).get(mode, off)
    return cfg


def new_stats():
    return {"denied_cmd": 0, "asked_cmd": 0, "sensitive_file": 0, "denied_secret": 0}


class State:
    def __init__(self, payload):
        base = payload.get("artifactDirectoryPath") or os.path.join(ROOT, ".data")
        d = os.path.join(base, "scratch")
        os.makedirs(d, exist_ok=True)
        self.cid = payload.get("conversationId", "")
        self.path = os.path.join(d, ".safety_guard_state.json")

    def __enter__(self):
        self.lock = open(self.path + ".lock", "w")
        if fcntl:
            fcntl.flock(self.lock, fcntl.LOCK_EX)
        try:
            with open(self.path, encoding="utf-8") as f:
                self.all = json.load(f)
        except Exception:
            self.all = {}
        self.cur = self.all.setdefault(self.cid, {"stats": new_stats()})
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


def norm_posix(path):
    return os.path.normpath(path).replace("\\", "/")


def extract_path(args, cfg):
    for k in cfg.get("path_keys", []):
        v = args.get(k)
        if isinstance(v, str) and v.strip():
            return norm_posix(v.strip())
    return ""


def is_sensitive_path(path, cfg):
    if not path:
        return False
    low = path.lower()
    base = os.path.basename(low)
    for suf in cfg.get("safe_template_suffixes", []):
        if base.endswith(suf.lower()):
            return False
    for marker in cfg.get("sensitive_path_markers", []):
        if marker.lower() in low:
            return True
    if base in {n.lower() for n in cfg.get("sensitive_file_names", [])}:
        return True
    for ext in cfg.get("sensitive_file_exts", []):
        if base.endswith(ext.lower()):
            return True
    return False


def extract_written_texts(name, args):
    texts = []
    if name == "write_to_file":
        v = args.get("CodeContent")
        if isinstance(v, str):
            texts.append(v)
    elif name == "replace_file_content":
        v = args.get("ReplacementContent")
        if isinstance(v, str):
            texts.append(v)
    elif name == "multi_replace_file_content":
        chunks = args.get("ReplacementChunks")
        if isinstance(chunks, list):
            for ch in chunks:
                if isinstance(ch, dict) and isinstance(ch.get("ReplacementContent"), str):
                    texts.append(ch["ReplacementContent"])
    return texts


def find_secret(text, cfg):
    if not text:
        return None
    placeholders = [p.upper() for p in cfg.get("placeholder_markers", [])]
    for pat in cfg.get("secret_patterns", []):
        rx = pat.get("regex")
        if not rx:
            continue
        for m in re.finditer(rx, text):
            token_upper = m.group(0).upper()
            if any(ph in token_upper for ph in placeholders):
                continue
            return pat.get("name", "secret")
    return None


def bump_stat(payload, key):
    try:
        with State(payload) as st:
            st["stats"][key] = st["stats"].get(key, 0) + 1
    except Exception:
        pass


def on_session_start(payload, cfg):
    if cfg["_m"].get("session_hint"):
        return {"injectSteps": [{"systemMessage": {"systemMessage": SESSION_HINT}}]}
    return {}


def on_pre_tool(payload, cfg):
    m = cfg["_m"]
    if not any(m.get(k) for k in ("destructive_cmd", "sensitive_files", "secret_scan")):
        return {}

    call = payload.get("toolCall") or {}
    name = call.get("name", "")
    args = call.get("args") or {}

    if name == cfg.get("command_tool"):
        cmd = str(args.get("CommandLine", ""))
        if m.get("destructive_cmd"):
            for rx in cfg.get("deny_cmd_patterns", []):
                if re.search(rx, cmd):
                    bump_stat(payload, "denied_cmd")
                    return {
                        "decision": "deny",
                        "reason": "[safety-guard] 命中高危命令规则，已阻止执行。请检查目标路径或改用安全命令。",
                    }
            for rx in cfg.get("force_ask_cmd_patterns", []):
                if re.search(rx, cmd):
                    bump_stat(payload, "asked_cmd")
                    return {
                        "decision": "force_ask",
                        "reason": "[safety-guard] 检测到不可逆或高风险命令，请用户明确确认后再执行。",
                    }
        if m.get("secret_scan"):
            hit = find_secret(cmd, cfg)
            if hit:
                bump_stat(payload, "denied_secret")
                return {
                    "decision": "deny",
                    "reason": f"[safety-guard] 命令行中检测到疑似明文密钥（{hit}），已拦截。请改用环境变量。",
                }
        return {}

    is_read = name in cfg.get("read_tools", [])
    is_edit = name in cfg.get("edit_tools", [])
    if not is_read and not is_edit:
        return {}

    if m.get("secret_scan") and is_edit:
        for txt in extract_written_texts(name, args):
            hit = find_secret(txt, cfg)
            if hit:
                bump_stat(payload, "denied_secret")
                return {
                    "decision": "deny",
                    "reason": f"[safety-guard] 写入内容检测到疑似明文密钥（{hit}），已阻止落盘。请改用环境变量或凭证提示。",
                }

    if m.get("sensitive_files"):
        p = extract_path(args, cfg)
        if is_sensitive_path(p, cfg):
            bump_stat(payload, "sensitive_file")
            if is_edit:
                return {
                    "decision": "force_ask",
                    "reason": f"[safety-guard] 正在修改敏感凭证文件 `{os.path.basename(p)}`，请用户确认。",
                }
            action = m.get("sensitive_read_action", "ask")
            if action == "deny":
                return {
                    "decision": "deny",
                    "reason": f"[safety-guard] strict 模式禁止读取敏感文件 `{os.path.basename(p)}`。",
                }
            return {
                "decision": "ask",
                "reason": f"[safety-guard] 正在读取敏感文件 `{os.path.basename(p)}`，确认是否允许？",
            }

    return {}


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
                append_metric(dict(st["stats"], ts=int(time.time()),
                                   conversationId=payload.get("conversationId", "")))
            except Exception:
                pass
        st["stats"] = new_stats()
    return {}


HANDLERS = {
    "SessionStart": on_session_start,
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
