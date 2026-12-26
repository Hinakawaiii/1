#!/usr/bin/env python3
"""git-hygiene hook entrypoint (stdlib only, fail-open).

Dispatches on `hookEventName`:
  PreToolUse(run_command) ->
    1) block/confirm `--no-verify` on git commit/push
    2) block explicit staging of runtime/cache artifacts (.data, __pycache__, *.pyc)
    3) warn (ask) on broad `git add .` / `-A` when unignored dirty dirs exist
    4) in strict mode, ask before committing directly on protected branches
  Stop -> flush turn hygiene metrics if any check triggered.

Pass-through emits `{}`. Never emits `{"decision": "allow"}`.
"""
import json
import os
import re
import shlex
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
            "no_verify_guard": True,
            "artifact_stage_guard": True,
            "broad_add_guard": True,
            "protect_branch_commit": False,
            "no_verify_action": "ask",
        }
    },
    "protected_branches": ["main", "master"],
    "dirty_artifact_names": [".data", "__pycache__", ".pytest_cache", ".DS_Store", "node_modules", ".venv"],
    "dirty_artifact_exts": [".pyc", ".pyo", ".tmp"],
    "metrics": True,
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    mode = os.environ.get("GIT_HYGIENE_MODE") or cfg.get("mode", "balanced")
    off = {
        "no_verify_guard": False,
        "artifact_stage_guard": False,
        "broad_add_guard": False,
        "protect_branch_commit": False,
        "no_verify_action": "ask",
    }
    cfg["_m"] = cfg.get("modes", {}).get(mode, off)
    return cfg


def state_file_path(payload):
    base = payload.get("artifactDirectoryPath") or os.path.join(ROOT, ".data")
    return os.path.join(base, "scratch", ".git_hygiene_state.json")


def new_stats():
    return {"blocked_no_verify": 0, "blocked_artifact": 0, "asked_broad_add": 0, "asked_branch": 0}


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
        self.cur = self.all.setdefault(self.cid, new_stats())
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


def bump_stat(payload, key):
    try:
        with State(payload) as st:
            st[key] = st.get(key, 0) + 1
    except Exception:
        pass


def parse_git_tokens(cmd):
    """Extract subcommand & args for the git invocation (supports `git -C dir ...`)."""
    try:
        tokens = shlex.split(cmd)
    except ValueError:
        tokens = cmd.split()
    if not tokens:
        return None, [], None
    # Locate 'git'
    idx = next((i for i, t in enumerate(tokens) if os.path.basename(t).lower() in ("git", "git.exe")), None)
    if idx is None:
        return None, [], None
    repo_dir = None
    i = idx + 1
    while i < len(tokens):
        tok = tokens[i]
        if tok == "-C" and i + 1 < len(tokens):
            repo_dir = tokens[i + 1]
            i += 2
        elif tok.startswith("-"):
            i += 1
        else:
            return tok, tokens[i + 1:], repo_dir
    return None, [], repo_dir


def find_git_root(start_dir):
    if not start_dir:
        return None
    cur = os.path.abspath(os.path.expanduser(start_dir))
    while True:
        if os.path.exists(os.path.join(cur, ".git")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def current_branch(repo_root):
    if not repo_root:
        return None
    head_path = os.path.join(repo_root, ".git", "HEAD")
    if not os.path.isfile(head_path):
        return None
    try:
        with open(head_path, encoding="utf-8") as f:
            val = f.read().strip()
        prefix = "ref: refs/heads/"
        return val[len(prefix):] if val.startswith(prefix) else None
    except OSError:
        return None


def unignored_dirty_artifacts(repo_root, cfg):
    if not repo_root or not os.path.isdir(repo_root):
        return []
    gi_path = os.path.join(repo_root, ".gitignore")
    gi_text = ""
    if os.path.isfile(gi_path):
        try:
            with open(gi_path, encoding="utf-8") as f:
                gi_text = f.read()
        except OSError:
            pass
    dirty_names = set(cfg.get("dirty_artifact_names", []))
    found = []
    try:
        for entry in os.listdir(repo_root):
            if entry in dirty_names and entry not in gi_text:
                found.append(entry)
    except OSError:
        pass
    return sorted(found)


def is_explicit_dirty_arg(arg, cfg):
    norm = arg.replace("\\", "/")
    parts = [p for p in norm.split("/") if p and p != "."]
    dirty_names = set(cfg.get("dirty_artifact_names", []))
    if any(p in dirty_names for p in parts):
        return True
    low = norm.lower()
    return any(low.endswith(ext.lower()) for ext in cfg.get("dirty_artifact_exts", []))


def on_pre_tool(payload, cfg):
    m = cfg["_m"]
    if not any(m.get(k) for k in ("no_verify_guard", "artifact_stage_guard", "broad_add_guard", "protect_branch_commit")):
        return {}
    call = payload.get("toolCall") or {}
    if call.get("name") != "run_command":
        return {}
    cmd = str((call.get("args") or {}).get("CommandLine", ""))
    if not re.search(r"\bgit\b", cmd):
        return {}  # fast path

    subcmd, args, c_dir = parse_git_tokens(cmd)
    if not subcmd:
        return {}

    # 1) --no-verify guard
    if m.get("no_verify_guard") and subcmd in ("commit", "push"):
        if "--no-verify" in args or (subcmd == "commit" and "-n" in args):
            bump_stat(payload, "blocked_no_verify")
            act = m.get("no_verify_action", "ask")
            return {
                "decision": act if act in ("ask", "deny", "force_ask") else "ask",
                "reason": "[git-hygiene] 检测到 `--no-verify`（跳过 Git 校验钩子），请移除该参数或由用户确认。",
            }

    # 2) Explicit dirty artifact staging
    if m.get("artifact_stage_guard") and subcmd == "add":
        bad = [a for a in args if not a.startswith("-") and is_explicit_dirty_arg(a, cfg)]
        if bad:
            bump_stat(payload, "blocked_artifact")
            return {
                "decision": "deny",
                "reason": f"[git-hygiene] 阻止暂存运行/缓存产物（{', '.join(bad[:3])}），避免污染仓库历史。",
            }

    base_dir = c_dir or payload.get("cwd")
    repo_root = find_git_root(base_dir)

    # 3) Broad `git add .` / `-A` when unignored dirty directories exist
    if m.get("broad_add_guard") and subcmd == "add":
        broad = any(a in (".", "-A", "--all") for a in args)
        if broad:
            dirty = unignored_dirty_artifacts(repo_root, cfg)
            if dirty:
                bump_stat(payload, "asked_broad_add")
                return {
                    "decision": "ask",
                    "reason": (
                        f"[git-hygiene] 工作区存在未忽略的运行/缓存目录（{', '.join(dirty)}），"
                        "宽泛 `git add` 可能一并暂存。建议改用 `git add <具体路径>`，或确认继续。"
                    ),
                }

    # 4) Protected branch commit guard
    if m.get("protect_branch_commit") and subcmd == "commit":
        br = current_branch(repo_root)
        if br and br in cfg.get("protected_branches", []):
            bump_stat(payload, "asked_branch")
            return {
                "decision": "ask",
                "reason": f"[git-hygiene] 当前位于受保护分支 `{br}`，确认直接提交（而非新建特性分支）？",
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
    sp = state_file_path(payload)
    if not os.path.isfile(sp):
        return {}
    with State(payload) as st:
        total = sum(int(st.get(k, 0)) for k in new_stats())
        if cfg.get("metrics", True) and total > 0:
            try:
                append_metric(dict(st, ts=int(time.time()), conversationId=payload.get("conversationId", "")))
            except Exception:
                pass
        for k, v in new_stats().items():
            st[k] = v
    return {}


HANDLERS = {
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
