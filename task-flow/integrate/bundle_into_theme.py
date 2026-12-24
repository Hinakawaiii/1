#!/usr/bin/env python3
"""Bundle the task-flow hooks into an existing plugin directory (e.g. a theme plugin).

    python3 bundle_into_theme.py <plugin_dir> [--full] [--dry-run] [--force]

What it does (and nothing else):
  * copies scripts/task_flow.py and config.json to <plugin_dir>/task-flow/
  * adds a "task-flow" entry to <plugin_dir>/hooks.json (creates the file if absent),
    with command paths rewritten to ./task-flow/scripts/task_flow.py
It never edits plugin.json, themes, assets or any other file. --dry-run prints the
plan without writing. Refuses to overwrite an existing "task-flow" hook entry or
<plugin_dir>/task-flow/ unless --force.
"""
import argparse
import json
import os
import shutil
import sys

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def build_hooks(full):
    name = "hooks.full.json" if full else "hooks.json"
    with open(os.path.join(SRC, name), encoding="utf-8") as f:
        hooks = json.load(f)["task-flow"]
    text = json.dumps(hooks).replace("./scripts/task_flow.py", "./task-flow/scripts/task_flow.py")
    return json.loads(text)


def plan(target, full, force):
    """Return (actions, errors). Pure: does not touch the filesystem."""
    errs, acts = [], []
    if not os.path.isfile(os.path.join(target, "plugin.json")):
        return [], [f"{target} 不是插件目录（缺少 plugin.json）"]
    dest = os.path.join(target, "task-flow")
    if os.path.exists(dest) and not force:
        errs.append(f"{dest} 已存在（用 --force 覆盖）")
    hp = os.path.join(target, "hooks.json")
    existing = {}
    if os.path.isfile(hp):
        try:
            with open(hp, encoding="utf-8") as f:
                existing = json.load(f)
        except Exception as e:
            errs.append(f"无法解析 {hp}: {e}")
        if "task-flow" in existing and not force:
            errs.append(f"{hp} 已含 task-flow 条目（用 --force 覆盖）")
    acts.append(("copy", os.path.join(SRC, "scripts", "task_flow.py"), os.path.join(dest, "scripts", "task_flow.py")))
    acts.append(("copy", os.path.join(SRC, "config.json"), os.path.join(dest, "config.json")))
    merged = dict(existing)
    merged["task-flow"] = build_hooks(full)
    acts.append(("write-hooks", hp, merged))
    return acts, errs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plugin_dir")
    ap.add_argument("--full", action="store_true", help="include PreToolUse for per-call timing")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    target = os.path.abspath(a.plugin_dir)
    acts, errs = plan(target, a.full, a.force)
    if errs:
        print("\n".join("错误: " + e for e in errs), file=sys.stderr)
        return 1
    for kind, src, dst in acts:
        print(("[dry-run] " if a.dry_run else "") + (f"copy  {src} -> {dst}" if kind == "copy" else f"write {src}"))
        if a.dry_run:
            continue
        if kind == "copy":
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
        else:
            with open(src, "w", encoding="utf-8") as f:
                json.dump(dst, f, indent=2, ensure_ascii=False)
                f.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
