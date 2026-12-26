#!/usr/bin/env python3
"""spec-sync: zero-hook Markdown link, argparse CLI drift, and plan progress checker."""
import argparse
import ast
import json
import os
import re
import sys

ROOT = os.environ.get("PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULTS = {
    "skip_dirs": [".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".data", "dist", "build"],
    "plan_dirs": ["docs/plans", "docs/specs"],
    "ignore_link_prefixes": ["http://", "https://", "mailto:", "tel:", "file://", "conversation://"],
}

MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HTML_IMG_RE = re.compile(r"<img\b[^>]*\bsrc=[\"']([^\"']+)[\"']", re.IGNORECASE)
CHECKBOX_DONE_RE = re.compile(r"^\s*(?:[-*]|\d+\.)\s+\[[xX]\]\s+|^\|.*✅")
CHECKBOX_TODO_RE = re.compile(r"^\s*(?:[-*]|\d+\.)\s+\[ \]\s+|^\|.*⬜")


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return cfg


def walk_files(repo_root, exts, cfg):
    skip = set(cfg.get("skip_dirs", []))
    out = []
    for cur, dirs, files in os.walk(repo_root):
        dirs[:] = sorted(d for d in dirs if d not in skip and not d.startswith("."))
        for fn in sorted(files):
            if os.path.splitext(fn)[1].lower() in exts:
                fp = os.path.join(cur, fn)
                out.append((fp, os.path.relpath(fp, repo_root).replace("\\", "/")))
    return out


def check_links(repo_root, cfg):
    repo_root = os.path.abspath(os.path.expanduser(repo_root))
    ignore = tuple(cfg.get("ignore_link_prefixes", []))
    md_files = walk_files(repo_root, {".md"}, cfg)
    broken = []

    for fp, rel in md_files:
        with open(fp, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
        in_fence = False
        md_dir = os.path.dirname(fp)
        for ln, line in enumerate(lines, 1):
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            targets = [m.group(1) for m in MD_LINK_RE.finditer(line)]
            targets.extend(m.group(1) for m in HTML_IMG_RE.finditer(line))
            for tgt in targets:
                if not tgt or tgt.startswith("#") or tgt.startswith(ignore):
                    continue
                path_part = tgt.split("#", 1)[0].strip()
                if not path_part:
                    continue
                c1 = os.path.normpath(os.path.join(md_dir, path_part))
                c2 = os.path.normpath(os.path.join(repo_root, path_part))
                if not (os.path.exists(c1) or os.path.exists(c2)):
                    broken.append({"file": rel, "line": ln, "target": tgt})
    return {"markdown_files": len(md_files), "broken_links": broken}


def extract_argparse_flags(py_path):
    with open(py_path, encoding="utf-8", errors="replace") as f:
        tree = ast.parse(f.read(), filename=py_path)
    flags = set()
    has_argparse = False
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "argparse":
            has_argparse = True
        elif isinstance(node, ast.Import) and any(a.name == "argparse" for a in node.names):
            has_argparse = True
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add_argument":
            for arg in node.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value.startswith("-"):
                    flags.add(arg.value)
    return has_argparse, flags


def check_cli_drift(repo_root, cfg):
    repo_root = os.path.abspath(os.path.expanduser(repo_root))
    py_files = walk_files(repo_root, {".py"}, cfg)
    cli_specs = {}  # basename -> {"rel": rel, "flags": set}
    for fp, rel in py_files:
        try:
            has_ap, flags = extract_argparse_flags(fp)
        except Exception:
            continue
        if has_ap:
            base = os.path.basename(rel)
            if base in cli_specs:
                cli_specs[base]["flags"].update(flags)
            else:
                cli_specs[base] = {"rel": rel, "flags": set(flags) | {"-h", "--help"}}

    md_files = walk_files(repo_root, {".md"}, cfg)
    drifts = []
    for fp, rel in md_files:
        with open(fp, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
        for ln, line in enumerate(lines, 1):
            for script_name, spec in cli_specs.items():
                if script_name not in line:
                    continue
                # Extract part of command starting from script_name
                after = line.split(script_name, 1)[1]
                used_flags = re.findall(r"(?:^|\s)(--[A-Za-z0-9][A-Za-z0-9_-]*)", after)
                for uf in used_flags:
                    if uf not in spec["flags"]:
                        drifts.append({
                            "doc": rel,
                            "line": ln,
                            "script": spec["rel"],
                            "unknown_flag": uf,
                        })
    return {"cli_scripts": len(cli_specs), "drifts": drifts}


def summarize_plans(repo_root, cfg):
    repo_root = os.path.abspath(os.path.expanduser(repo_root))
    plan_dirs = tuple(d.strip("/") for d in cfg.get("plan_dirs", []))
    md_files = walk_files(repo_root, {".md"}, cfg)
    items = []
    for fp, rel in md_files:
        if not (rel.startswith(plan_dirs) or os.path.basename(rel).upper() in ("README.MD", "TODO.MD")):
            continue
        with open(fp, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
        done = sum(1 for l in lines if CHECKBOX_DONE_RE.search(l))
        todo = sum(1 for l in lines if CHECKBOX_TODO_RE.search(l))
        if done + todo > 0:
            items.append({"file": rel, "done": done, "todo": todo, "total": done + todo})
    return {"plans": items}


def main():
    cfg = load_config()
    p = argparse.ArgumentParser(prog="spec_sync.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("links", "cli-drift", "plans"):
        sp = sub.add_parser(name)
        sp.add_argument("--root", default=".")
        sp.add_argument("--json", action="store_true")
    a = p.parse_args()

    if a.cmd == "links":
        res = check_links(a.root, cfg)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        print(f"Spec Sync Links: {res['markdown_files']} .md files, {len(res['broken_links'])} broken")
        for b in res["broken_links"]:
            print(f"  ! {b['file']}:{b['line']} -> {b['target']}")
        return 1 if res["broken_links"] else 0

    if a.cmd == "cli-drift":
        res = check_cli_drift(a.root, cfg)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        print(f"Spec Sync CLI Drift: {res['cli_scripts']} argparse scripts, {len(res['drifts'])} unknown flags in docs")
        for d in res["drifts"]:
            print(f"  ! {d['doc']}:{d['line']} references `{d['unknown_flag']}` not found in {d['script']}")
        return 1 if res["drifts"] else 0

    if a.cmd == "plans":
        res = summarize_plans(a.root, cfg)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if not res["plans"]:
            print("No checklists found.")
            return 0
        for pl in res["plans"]:
            pct = round(100 * pl["done"] / pl["total"])
            print(f"- {pl['file']}: {pl['done']}/{pl['total']} ({pct}%)")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
