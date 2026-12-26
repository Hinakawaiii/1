#!/usr/bin/env python3
"""verify-gate hook entrypoint (stdlib only, fail-open).

Dispatches on `hookEventName`:
  PreInvocation -> reset per-turn tracking on invocationNum==0; inject any
                   syntax errors detected in the previous PostToolUse step.
  PostToolUse   -> track edited code files, run side-effect-free syntax checks
                   (.py via compile(), .json via json.loads), and clear dirty
                   state when a test/lint command succeeds.
  Stop          -> if NO_TOOL_CALL & not continuationActive & unverified edits
                   or syntax errors remain, ask to continue ONCE per turn;
                   otherwise log metrics and clear turn state.

Any exception -> print {} and exit 0.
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
            "syntax_check": True,
            "stop_gate": True,
            "require_verify_for_edits": True,
        }
    },
    "edit_tools": ["write_to_file", "replace_file_content", "multi_replace_file_content"],
    "command_tool": "run_command",
    "path_keys": ["TargetFile", "AbsolutePath", "Path"],
    "code_exts": [".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java", ".c", ".cpp", ".json"],
    "syntax_check_exts": [".py", ".json"],
    "ignore_path_markers": ["/scratch/", "/.data/", "/.gemini/"],
    "verify_cmd_patterns": [],
    "metrics": True,
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    mode = os.environ.get("VERIFY_GATE_MODE") or cfg.get("mode", "balanced")
    off = {"syntax_check": False, "stop_gate": False, "require_verify_for_edits": False}
    cfg["_m"] = cfg.get("modes", {}).get(mode, off)
    return cfg


def new_turn():
    return {
        "dirty": [],
        "lint_errors": {},
        "verified": False,
        "stop_nudged": False,
        "edited_count": 0,
        "syntax_errors": 0,
        "nudged_stop": 0,
    }


def state_file_path(payload):
    base = payload.get("artifactDirectoryPath") or os.path.join(ROOT, ".data")
    d = os.path.join(base, "scratch")
    return os.path.join(d, ".verify_gate_state.json")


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
    return os.path.normpath(p).replace("\\", "/")


def extract_path(args, cfg):
    for k in cfg.get("path_keys", []):
        v = args.get(k)
        if isinstance(v, str) and v.strip():
            return os.path.expanduser(v.strip())
    return ""


def is_tracked_code(path, cfg):
    if not path:
        return False
    posix = norm_posix(path).lower()
    for m in cfg.get("ignore_path_markers", []):
        if m.lower() in posix:
            return False
    ext = os.path.splitext(posix)[1]
    return ext in {e.lower() for e in cfg.get("code_exts", [])}


def check_syntax(path, cfg):
    """Return error string if syntax is invalid, else None. Side-effect free."""
    ext = os.path.splitext(path)[1].lower()
    if ext not in {e.lower() for e in cfg.get("syntax_check_exts", [])}:
        return None
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            src = f.read()
    except OSError:
        return None
    if ext == ".py":
        try:
            compile(src, path, "exec")
        except SyntaxError as e:
            return f"line {e.lineno or '?'}: {e.msg}"
    elif ext == ".json":
        try:
            json.loads(src)
        except ValueError as e:
            return str(e)
    return None


def is_verify_cmd(cmd, cfg):
    for rx in cfg.get("verify_cmd_patterns", []):
        if re.search(rx, cmd):
            return True
    return False


def on_pre_invocation(payload, cfg):
    m = cfg["_m"]
    if not any(m.values()):
        return {}
    n = int(payload.get("invocationNum", 0) or 0)
    sp = state_file_path(payload)
    if n > 0 and not os.path.isfile(sp):
        return {}
    errs = {}
    with State(payload) as st:
        if n == 0:
            for k, v in new_turn().items():
                st[k] = v
            return {}
        if st.get("lint_errors"):
            errs = dict(st["lint_errors"])
            st["lint_errors"] = {}
    if not errs:
        return {}
    lines = [f"- {os.path.basename(p)}: {msg}" for p, msg in list(errs.items())[:5]]
    text = "[verify-gate] 上一次编辑引入了语法错误，请优先修复：\n" + "\n".join(lines)
    return {"injectSteps": [{"systemMessage": {"systemMessage": text}}]}


def on_post_tool(payload, cfg):
    m = cfg["_m"]
    if not any(m.values()):
        return {}
    call = payload.get("toolCall") or {}
    name = call.get("name", "")
    args = call.get("args") or {}

    if name in cfg.get("edit_tools", []):
        if payload.get("error"):
            return {}
        path = extract_path(args, cfg)
        if not is_tracked_code(path, cfg):
            return {}
        err = check_syntax(path, cfg) if m.get("syntax_check") else None
        norm = norm_posix(path)
        with State(payload) as st:
            if norm not in st["dirty"]:
                st["dirty"].append(norm)
            st["edited_count"] = st.get("edited_count", 0) + 1
            st["verified"] = False
            if err:
                st["lint_errors"][norm] = err
                st["syntax_errors"] = st.get("syntax_errors", 0) + 1
            else:
                st["lint_errors"].pop(norm, None)
        return {}

    if name == cfg.get("command_tool"):
        cmd = str(args.get("CommandLine", ""))
        if not payload.get("error") and is_verify_cmd(cmd, cfg):
            if os.path.isfile(state_file_path(payload)):
                with State(payload) as st:
                    st["verified"] = True
                    st["dirty"] = []
                    st["lint_errors"] = {}
        return {}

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
    m = cfg["_m"]
    sp = state_file_path(payload)
    if not any(m.values()):
        return {}

    if os.path.isfile(sp):
        with State(payload) as st:
            reason_code = payload.get("terminationReason", "NO_TOOL_CALL")
            cont_active = bool(payload.get("continuationActive", False))
            if (
                m.get("stop_gate")
                and reason_code == "NO_TOOL_CALL"
                and not cont_active
                and not st.get("stop_nudged")
            ):
                if st.get("lint_errors"):
                    st["stop_nudged"] = True
                    st["nudged_stop"] = st.get("nudged_stop", 0) + 1
                    files = ", ".join(os.path.basename(p) for p in list(st["lint_errors"])[:5])
                    return {
                        "decision": "continue",
                        "reason": f"[verify-gate] 仍有未修复的语法错误（{files}），请修复并校验后再结束。",
                    }
                if m.get("require_verify_for_edits") and st.get("dirty") and not st.get("verified"):
                    st["stop_nudged"] = True
                    st["nudged_stop"] = st.get("nudged_stop", 0) + 1
                    files = ", ".join(os.path.basename(p) for p in st["dirty"][:5])
                    return {
                        "decision": "continue",
                        "reason": (
                            f"[verify-gate] 本回合修改了代码文件（{files}）但尚未运行验证命令。"
                            "请先跑相关单测或语法检查后再收尾；若确实无法运行，请在回复中注明未验证范围。"
                        ),
                    }

            if cfg.get("metrics", True):
                try:
                    append_metric({
                        "ts": int(time.time()),
                        "conversationId": payload.get("conversationId", ""),
                        "edited_count": st.get("edited_count", 0),
                        "syntax_errors": st.get("syntax_errors", 0),
                        "verified": bool(st.get("verified", False)),
                        "nudged_stop": st.get("nudged_stop", 0),
                    })
                except Exception:
                    pass
            for k, v in new_turn().items():
                st[k] = v
    elif cfg.get("metrics", True):
        try:
            append_metric({
                "ts": int(time.time()),
                "conversationId": payload.get("conversationId", ""),
                "edited_count": 0,
                "syntax_errors": 0,
                "verified": False,
                "nudged_stop": 0,
            })
        except Exception:
            pass
    return {}


HANDLERS = {
    "PreInvocation": on_pre_invocation,
    "PostToolUse": on_post_tool,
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
