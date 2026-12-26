#!/usr/bin/env python3
"""smart-test-runner: zero-dependency AST test router + compact runner (MCP + CLI).

Tools:
  - affected_tests(root, changed_files)
  - run_compact_tests(root, targets, runner="auto", max_fail_lines=20)
"""
import argparse
import ast
from collections import defaultdict, deque
import json
import os
import re
import subprocess
import sys

ROOT = os.environ.get("PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULTS = {
    "test_dirs": ["tests", "test"],
    "skip_dirs": [".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".data", "dist", "build"],
    "default_max_fail_lines": 20,
    "default_timeout_sec": 60,
    "max_targets": 25,
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return cfg


def is_test_rel(rel, test_dirs):
    norm = rel.replace("\\", "/")
    base = os.path.basename(norm)
    parts = norm.split("/")
    if not norm.endswith(".py"):
        return False
    if base.startswith("test_") or base.endswith("_test.py"):
        return True
    return len(parts) > 1 and parts[0] in test_dirs and base != "__init__.py" and base != "conftest.py" and base != "fakes.py"


def build_module_index(repo_root, cfg):
    skip = set(cfg.get("skip_dirs", []))
    mod_to_rel = {}
    rel_to_mod = {}
    py_files = []
    for cur, dirs, files in os.walk(repo_root):
        dirs[:] = sorted(d for d in dirs if d not in skip and not d.startswith("."))
        for fn in sorted(files):
            if not fn.endswith(".py"):
                continue
            fp = os.path.join(cur, fn)
            rel = os.path.relpath(fp, repo_root).replace("\\", "/")
            py_files.append(rel)
            parts = rel[:-3].split("/")
            if parts[-1] == "__init__":
                parts = parts[:-1]
            if parts:
                mod = ".".join(parts)
                mod_to_rel[mod] = rel
                rel_to_mod[rel] = mod
    return py_files, mod_to_rel, rel_to_mod


def _resolve_relative(cur_rel, level, module):
    pkg_parts = cur_rel.replace("\\", "/").split("/")[:-1]
    if level > 1:
        up = level - 1
        pkg_parts = pkg_parts[:-up] if up <= len(pkg_parts) else []
    if module:
        return ".".join(pkg_parts + module.split(".")) if pkg_parts else module
    return ".".join(pkg_parts)


def parse_imports(repo_root, rel, mod_to_rel, rel_to_mod):
    fp = os.path.join(repo_root, rel)
    try:
        with open(fp, encoding="utf-8", errors="replace") as f:
            tree = ast.parse(f.read(), filename=rel)
    except Exception:
        return set()

    deps = set()

    def add_mod(mname):
        if not mname:
            return
        cur = mname
        while cur:
            if cur in mod_to_rel:
                deps.add(mod_to_rel[cur])
                return
            if "." not in cur:
                break
            cur = cur.rsplit(".", 1)[0]

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                add_mod(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = _resolve_relative(rel, node.level, node.module)
                add_mod(base)
                for alias in node.names:
                    if alias.name != "*":
                        add_mod(f"{base}.{alias.name}" if base else alias.name)
            elif node.module:
                add_mod(node.module)
                for alias in node.names:
                    if alias.name != "*":
                        add_mod(f"{node.module}.{alias.name}")
    deps.discard(rel)
    return deps


def find_affected_tests(repo_root, changed_files, cfg):
    repo_root = os.path.abspath(os.path.expanduser(repo_root))
    if not os.path.isdir(repo_root):
        raise FileNotFoundError(f"Repository root not found: {repo_root}")

    test_dirs = set(cfg.get("test_dirs", ["tests", "test"]))
    py_files, mod_to_rel, rel_to_mod = build_module_index(repo_root, cfg)

    rev_deps = defaultdict(set)
    for rel in py_files:
        for dep in parse_imports(repo_root, rel, mod_to_rel, rel_to_mod):
            rev_deps[dep].add(rel)

    norm_changed = []
    for f in changed_files:
        p = os.path.abspath(os.path.join(repo_root, f)) if not os.path.isabs(f) else os.path.abspath(f)
        try:
            rel = os.path.relpath(p, repo_root).replace("\\", "/")
        except ValueError:
            continue
        if not rel.startswith(".."):
            norm_changed.append(rel)

    test_files = [r for r in py_files if is_test_rel(r, test_dirs)]
    test_set = set(test_files)

    reasons = {}
    q = deque()
    for ch in norm_changed:
        if ch in test_set:
            reasons.setdefault(ch, f"changed directly ({ch})")
        q.append((ch, 0, [ch]))

    seen = set(norm_changed)
    while q:
        cur, depth, trail = q.popleft()
        for parent in sorted(rev_deps.get(cur, ())):
            new_trail = trail + [parent]
            if parent in test_set and parent not in reasons:
                kind = "direct import" if depth == 0 else f"transitive ({depth + 1} hops)"
                reasons[parent] = f"{kind}: {' <- '.join(reversed(new_trail))}"
            if parent not in seen:
                seen.add(parent)
                q.append((parent, depth + 1, new_trail))

    # Stem fallback for dynamic imports / CLI scripts
    for ch in norm_changed:
        stem = os.path.splitext(os.path.basename(ch))[0].lower()
        if not stem or stem == "__init__":
            continue
        for tf in test_files:
            tbase = os.path.splitext(os.path.basename(tf))[0].lower()
            if tbase == f"test_{stem}" or tbase == f"{stem}_test" or f"_{stem}_" in tbase or tbase.endswith(f"_{stem}"):
                reasons.setdefault(tf, f"name match ({os.path.basename(ch)})")

    ordered = sorted(reasons.keys(), key=lambda t: (0 if "changed directly" in reasons[t] else 1 if "direct import" in reasons[t] else 2, t))
    return {"changed": norm_changed, "affected": [{"test": t, "reason": reasons[t]} for t in ordered], "total_tests": len(test_files)}


def _pick_python(repo_root):
    for cand in (
        os.path.join(repo_root, ".venv", "bin", "python"),
        os.path.join(repo_root, ".venv", "Scripts", "python.exe"),
    ):
        if os.path.isfile(cand):
            return cand
    return sys.executable


def _has_pytest(py_bin):
    try:
        p = subprocess.run([py_bin, "-B", "-m", "pytest", "--version"],
                           capture_output=True, text=True, timeout=5)
        return p.returncode == 0
    except Exception:
        return False


def compact_test_output(stdout, stderr, returncode, max_fail_lines):
    combined = "\n".join(x for x in (stdout, stderr) if x).splitlines()
    if returncode == 0:
        summary = [l for l in combined if re.search(r"\b(passed|Ran \d+ test|OK)\b", l)]
        tail = summary[-3:] if summary else combined[-5:]
        return "STATUS: PASS\n" + "\n".join(tail)

    fail_lines = []
    in_fail = False
    for line in combined:
        if re.match(r"^(FAIL:|ERROR:|FAILED |___+ .+ ___+|E\s+)", line):
            in_fail = True
        if in_fail:
            fail_lines.append(line)
        elif re.search(r"(AssertionError|Error:|Exception:|Ran \d+ test|failed)", line):
            fail_lines.append(line)
    if not fail_lines:
        fail_lines = combined[-max_fail_lines:]
    if len(fail_lines) > max_fail_lines:
        kept = fail_lines[:max_fail_lines // 2] + ["... (truncated) ..."] + fail_lines[-(max_fail_lines - max_fail_lines // 2):]
    else:
        kept = fail_lines
    return f"STATUS: FAIL (exit {returncode})\n" + "\n".join(kept)


def run_compact_tests(repo_root, targets=None, runner="auto", max_fail_lines=20, cfg=None):
    cfg = cfg or load_config()
    repo_root = os.path.abspath(os.path.expanduser(repo_root))
    if not os.path.isdir(repo_root):
        raise FileNotFoundError(f"Repository root not found: {repo_root}")

    targets = [t for t in (targets or []) if t]
    cap = int(cfg.get("max_targets", 25))
    if len(targets) > cap:
        targets = targets[:cap]

    py_bin = _pick_python(repo_root)
    use_pytest = (runner == "pytest") or (runner == "auto" and _has_pytest(py_bin))
    if use_pytest:
        cmd = [py_bin, "-B", "-m", "pytest", "-q", "--tb=short", "-o", "cache_dir=/tmp/str_pytest_cache"] + targets
    else:
        cmd = [py_bin, "-B", "-m", "unittest"] + (targets if targets else ["discover", "-s", "tests"])

    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    timeout = int(cfg.get("default_timeout_sec", 60))
    p = subprocess.run(cmd, cwd=repo_root, env=env, capture_output=True, text=True, timeout=timeout)
    header = f"Runner: {'pytest' if use_pytest else 'unittest'} | Targets: {', '.join(targets) if targets else 'discover'}"
    return header + "\n" + compact_test_output(p.stdout, p.stderr, p.returncode, int(max_fail_lines))


def tool_affected_tests(args, cfg):
    root = args.get("root") or "."
    changed = args.get("changed_files") or []
    if isinstance(changed, str):
        changed = [changed]
    res = find_affected_tests(root, changed, cfg)
    if not res["affected"]:
        return f"No affected tests mapped for {', '.join(res['changed']) or '(none)'} (scanned {res['total_tests']} test files)."
    lines = [f"Affected tests ({len(res['affected'])}/{res['total_tests']}):"]
    for item in res["affected"]:
        lines.append(f"- {item['test']}  ({item['reason']})")
    return "\n".join(lines)


def tool_run_compact_tests(args, cfg):
    root = args.get("root") or "."
    targets = args.get("targets") or []
    runner = args.get("runner") or "auto"
    max_lines = int(args.get("max_fail_lines") or cfg.get("default_max_fail_lines", 20))
    return run_compact_tests(root, targets, runner=runner, max_fail_lines=max_lines, cfg=cfg)


TOOL_SCHEMAS = [
    {
        "name": "affected_tests",
        "description": "Map changed Python files to affected test files using AST import graph and naming heuristics.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string", "description": "Repository root path"},
                "changed_files": {"type": "array", "items": {"type": "string"}, "description": "Changed file paths"},
            },
            "required": ["root", "changed_files"],
        },
    },
    {
        "name": "run_compact_tests",
        "description": "Run targeted Python tests without writing __pycache__ and return a compact summary.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "root": {"type": "string", "description": "Repository root path"},
                "targets": {"type": "array", "items": {"type": "string"}, "description": "Test file paths"},
                "runner": {"type": "string", "enum": ["auto", "pytest", "unittest"]},
                "max_fail_lines": {"type": "integer"},
            },
            "required": ["root"],
        },
    },
]

TOOL_HANDLERS = {
    "affected_tests": tool_affected_tests,
    "run_compact_tests": tool_run_compact_tests,
}


def handle_rpc(req, cfg):
    if not isinstance(req, dict):
        return None
    req_id = req.get("id")
    if req_id is None:
        return None
    method = req.get("method")
    params = req.get("params") or {}
    if method == "initialize":
        return {
            "jsonrpc": "2.0", "id": req_id,
            "result": {
                "protocolVersion": params.get("protocolVersion") or "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "smart-test-runner", "version": "0.1.0"},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOL_SCHEMAS}}
    if method == "tools/call":
        fn = TOOL_HANDLERS.get(params.get("name", ""))
        if not fn:
            return {"jsonrpc": "2.0", "id": req_id,
                    "result": {"content": [{"type": "text", "text": "Unknown tool"}], "isError": True}}
        try:
            txt = fn(params.get("arguments") or {}, cfg)
            return {"jsonrpc": "2.0", "id": req_id,
                    "result": {"content": [{"type": "text", "text": txt}], "isError": False}}
        except Exception as e:
            return {"jsonrpc": "2.0", "id": req_id,
                    "result": {"content": [{"type": "text", "text": str(e)}], "isError": True}}
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def serve_stdio(cfg):
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception as e:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(e)}}) + "\n")
            sys.stdout.flush()
            continue
        resp = handle_rpc(req, cfg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


def main():
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cfg = load_config()
    if len(sys.argv) <= 1:
        serve_stdio(cfg)
        return
    p = argparse.ArgumentParser(prog="smart_test_runner.py")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_aff = sub.add_parser("affected")
    p_aff.add_argument("--root", default=".")
    p_aff.add_argument("--files", nargs="+", required=True)

    p_run = sub.add_parser("run")
    p_run.add_argument("--root", default=".")
    p_run.add_argument("--targets", nargs="*", default=[])
    p_run.add_argument("--runner", default="auto", choices=["auto", "pytest", "unittest"])
    p_run.add_argument("--max-fail-lines", type=int, default=20)

    a = p.parse_args()
    if a.cmd == "affected":
        print(tool_affected_tests({"root": a.root, "changed_files": a.files}, cfg))
    elif a.cmd == "run":
        print(tool_run_compact_tests({"root": a.root, "targets": a.targets, "runner": a.runner, "max_fail_lines": a.max_fail_lines}, cfg))


if __name__ == "__main__":
    main()
