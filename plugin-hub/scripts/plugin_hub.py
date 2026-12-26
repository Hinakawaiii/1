#!/usr/bin/env python3
"""plugin-hub: zero-hook management toolkit for Antigravity plugin suites.

Subcommands:
  doctor  [--root DIR] [--bench]
  report  [--root DIR] [--data-root DIR] [--json] [--html FILE]
  profile <preset> [--root DIR] [--apply]
  sync    --source DIR --target DIR [--plugins NAME ...] [--apply]
"""
import argparse
import html
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VALID_EVENTS = {"SessionStart", "PreInvocation", "PostInvocation", "PreToolUse", "PostToolUse", "Stop"}
GROUPED_EVENTS = {"PreToolUse", "PostToolUse"}
SKIP_COPY_DIRS = {".data", "__pycache__", ".pytest_cache", ".git"}


def load_config():
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"presets": {}, "bytes_per_token": 4, "rules_budget_tokens": 20000, "max_rule_bytes": 24000}


def discover_plugins(root):
    root = os.path.abspath(os.path.expanduser(root))
    found = []
    if os.path.isfile(os.path.join(root, "plugin.json")):
        found.append({"name": os.path.basename(root), "dir": root, "is_root": True})
    if os.path.isdir(root):
        for entry in sorted(os.listdir(root)):
            sub = os.path.join(root, entry)
            if os.path.isdir(sub) and not entry.startswith(".") and os.path.isfile(os.path.join(sub, "plugin.json")):
                found.append({"name": entry, "dir": sub, "is_root": False})
    return found


def read_json_safe(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def inspect_hooks(hooks_path):
    issues = []
    events = {}
    commands = []
    try:
        data = read_json_safe(hooks_path)
    except Exception as e:
        return [f"invalid hooks.json: {e}"], events, commands
    if not isinstance(data, dict):
        return ["hooks.json root must be a JSON object"], events, commands
    for hook_name, spec in data.items():
        if not isinstance(spec, dict):
            issues.append(f"{hook_name}: hook spec must be object")
            continue
        for ev, handlers in spec.items():
            if ev == "enabled":
                continue
            if ev not in VALID_EVENTS:
                issues.append(f"{hook_name}: unknown event '{ev}'")
                continue
            if not isinstance(handlers, list):
                issues.append(f"{hook_name}.{ev}: must be array")
                continue
            events[ev] = events.get(ev, 0) + len(handlers)
            if ev in GROUPED_EVENTS:
                for grp in handlers:
                    if not isinstance(grp, dict) or "matcher" not in grp or not isinstance(grp.get("hooks"), list):
                        issues.append(f"{hook_name}.{ev}: grouped event requires 'matcher' and 'hooks' list")
                        continue
                    for h in grp["hooks"]:
                        if isinstance(h, dict) and h.get("command"):
                            commands.append((ev, grp["matcher"], h["command"]))
            else:
                for h in handlers:
                    if not isinstance(h, dict) or not h.get("command"):
                        issues.append(f"{hook_name}.{ev}: handler missing 'command'")
                    else:
                        commands.append((ev, "", h["command"]))
    return issues, events, commands


def bench_plugin_hook(plugin_dir, commands):
    if not commands:
        return None
    # Pick PreToolUse or PreInvocation if present, else first command
    chosen = next((c for c in commands if c[0] in ("PreToolUse", "PreInvocation")), commands[0])
    ev, _, cmd = chosen
    with tempfile.TemporaryDirectory() as tmp:
        payload = {
            "hookEventName": ev,
            "conversationId": "bench-1",
            "artifactDirectoryPath": tmp,
            "invocationNum": 1,
            "toolCall": {"id": "b1", "name": "list_dir", "args": {"DirectoryPath": tmp}},
        }
        env = dict(os.environ, PLUGIN_ROOT=plugin_dir, PLUGIN_DATA=os.path.join(tmp, "data"))
        times_ms = []
        for _ in range(3):
            t0 = time.perf_counter()
            p = subprocess.run(cmd, shell=True, input=json.dumps(payload),
                               capture_output=True, text=True, cwd=plugin_dir, env=env, timeout=5)
            dt = (time.perf_counter() - t0) * 1000.0
            if p.returncode != 0:
                return None
            times_ms.append(dt)
    return round(statistics.median(times_ms), 1)


def cmd_doctor(args, cfg):
    plugins = discover_plugins(args.root)
    if not plugins:
        print(f"No plugins found under {args.root}")
        return 1

    bpt = int(cfg.get("bytes_per_token", 4))
    max_rule = int(cfg.get("max_rule_bytes", 24000))
    budget_tok = int(cfg.get("rules_budget_tokens", 20000))

    total_rule_bytes = 0
    total_preinv_hooks = 0
    total_pretool_hooks = 0
    total_issues = 0
    bench_sum = 0.0

    print(f"Plugin Hub Doctor ({len(plugins)} plugins in {os.path.abspath(args.root)})\n")
    for p in plugins:
        pdir = p["dir"]
        pname = p["name"]
        issues = []
        manifest = {}
        try:
            manifest = read_json_safe(os.path.join(pdir, "plugin.json"))
            pname = manifest.get("name") or pname
        except Exception as e:
            issues.append(f"invalid plugin.json: {e}")

        # Rules check
        rule_bytes = 0
        rules_dir = os.path.join(pdir, "rules")
        if os.path.isdir(rules_dir):
            for fn in sorted(os.listdir(rules_dir)):
                fp = os.path.join(rules_dir, fn)
                if os.path.isfile(fp) and fn.endswith(".md"):
                    sz = os.path.getsize(fp)
                    rule_bytes += sz
                    if sz > max_rule:
                        issues.append(f"rules/{fn} exceeds {max_rule} bytes ({sz})")
        total_rule_bytes += rule_bytes

        # Hooks check
        hooks_path = os.path.join(pdir, "hooks.json")
        events = {}
        commands = []
        if os.path.isfile(hooks_path):
            h_issues, events, commands = inspect_hooks(hooks_path)
            issues.extend(h_issues)
            total_preinv_hooks += events.get("PreInvocation", 0)
            total_pretool_hooks += events.get("PreToolUse", 0)

        # MCP check
        mcp_path = os.path.join(pdir, "mcp_config.json")
        has_mcp = False
        if os.path.isfile(mcp_path):
            try:
                mdata = read_json_safe(mcp_path)
                if not isinstance(mdata.get("mcpServers"), dict):
                    issues.append("mcp_config.json missing 'mcpServers' object")
                else:
                    has_mcp = True
            except Exception as e:
                issues.append(f"invalid mcp_config.json: {e}")

        # Mode
        mode_str = "-"
        cfg_path = os.path.join(pdir, "config.json")
        if os.path.isfile(cfg_path):
            try:
                mode_str = read_json_safe(cfg_path).get("mode", "-")
            except Exception as e:
                issues.append(f"invalid config.json: {e}")

        bench_str = ""
        if args.bench and commands:
            ms = bench_plugin_hook(pdir, commands)
            if ms is not None:
                bench_sum += ms
                bench_str = f" | bench={ms}ms"
            else:
                bench_str = " | bench=ERR"

        caps = []
        if events:
            caps.append("hooks:" + ",".join(sorted(events)))
        if has_mcp:
            caps.append("mcp")
        if rule_bytes:
            caps.append(f"rules:{rule_bytes}B")
        if not caps:
            caps.append("theme/assets")

        status = "OK" if not issues else f"WARN({len(issues)})"
        total_issues += len(issues)
        ver = manifest.get("version", "?")
        print(f"- {pname} v{ver} [{status}] mode={mode_str} | {' | '.join(caps)}{bench_str}")
        for iss in issues:
            print(f"    ! {iss}")

    est_tokens = total_rule_bytes // max(1, bpt)
    print(
        f"\nSummary: rules={total_rule_bytes}B (~{est_tokens}/{budget_tok} tokens), "
        f"PreInvocation hooks={total_preinv_hooks}, PreToolUse hooks={total_pretool_hooks}, issues={total_issues}"
    )
    if args.bench:
        print(f"Estimated combined hook cold-start (sum of medians): ~{round(bench_sum, 1)}ms")
    return 1 if total_issues else 0


def collect_metrics(plugins, data_root):
    rows = []
    for p in plugins:
        name = p["name"]
        try:
            manifest = read_json_safe(os.path.join(p["dir"], "plugin.json"))
            name = manifest.get("name") or name
        except Exception:
            pass
        candidates = [os.path.join(p["dir"], ".data", "metrics.jsonl")]
        if data_root:
            candidates.insert(0, os.path.join(os.path.abspath(data_root), name, "metrics.jsonl"))
        mp = next((c for c in candidates if os.path.isfile(c)), None)
        if not mp:
            continue
        records = []
        with open(mp, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    records.append(json.loads(line))
                except Exception:
                    pass
        if not records:
            continue
        skip_keys = {"ts", "conversationId", "event", "complexity"}
        sums = {}
        means = {}
        for k in sorted({k for r in records for k in r if k not in skip_keys}):
            vals = [r[k] for r in records if isinstance(r.get(k), (int, float)) and not isinstance(r.get(k), bool)]
            bools = [1 if r[k] else 0 for r in records if isinstance(r.get(k), bool)]
            if vals:
                sums[k] = round(sum(vals), 2)
                means[k] = round(sum(vals) / len(vals), 2)
            elif bools:
                sums[k] = sum(bools)
                means[k] = round(sum(bools) / len(bools), 2)
        rows.append({"plugin": name, "turns": len(records), "path": mp, "sums": sums, "means": means})
    return rows


def render_html_report(rows):
    cards = []
    for r in rows:
        items = "".join(
            f"<tr><td>{html.escape(k)}</td><td>{html.escape(str(r['sums'][k]))}</td>"
            f"<td>{html.escape(str(r['means'][k]))}</td></tr>"
            for k in r["sums"]
        )
        cards.append(
            f"<section class='card'><h2>{html.escape(r['plugin'])}</h2>"
            f"<p class='meta'>Records: {r['turns']}</p>"
            f"<table><thead><tr><th>Metric</th><th>Sum</th><th>Avg/Record</th></tr></thead>"
            f"<tbody>{items}</tbody></table></section>"
        )
    body = "\n".join(cards) if cards else "<p>No metrics.jsonl records found.</p>"
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<title>Antigravity Plugin Hub Report</title>"
        "<style>body{font-family:system-ui,sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem;background:#0f1220;color:#eef1ff}"
        "h1{font-size:1.5rem}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:1rem}"
        ".card{background:#171b2e;border:1px solid #2b3252;border-radius:10px;padding:1rem}"
        "h2{margin:0 0 .25rem;font-size:1.1rem;color:#9ea8ff}.meta{margin:0 0 .75rem;color:#9aa3c4;font-size:.85rem}"
        "table{width:100%;border-collapse:collapse;font-size:.9rem}th,td{text-align:left;padding:.35rem .25rem;border-bottom:1px solid #252b47}"
        "</style></head><body><h1>Plugin Hub Telemetry Report</h1><div class='grid'>"
        + body + "</div></body></html>"
    )


def cmd_report(args, cfg):
    plugins = discover_plugins(args.root)
    rows = collect_metrics(plugins, args.data_root)
    if args.html:
        with open(args.html, "w", encoding="utf-8") as f:
            f.write(render_html_report(rows))
        print(f"Wrote HTML report to {args.html}")
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        print("No metrics.jsonl files found yet.")
        return 0
    for r in rows:
        stats = ", ".join(f"{k}: sum={r['sums'][k]} (avg={r['means'][k]})" for k in r["sums"])
        print(f"- {r['plugin']} ({r['turns']} records): {stats}")
    return 0


def cmd_profile(args, cfg):
    presets = cfg.get("presets", {})
    if args.preset not in presets:
        print(f"Unknown preset '{args.preset}'. Available: {', '.join(sorted(presets))}")
        return 1
    target_map = presets[args.preset]
    plugins = discover_plugins(args.root)
    changes = []
    for p in plugins:
        if p["is_root"]:
            continue
        cfg_path = os.path.join(p["dir"], "config.json")
        if not os.path.isfile(cfg_path):
            continue
        data = read_json_safe(cfg_path)
        name = p["name"]
        if name not in target_map or "mode" not in data:
            continue
        cur = data["mode"]
        nxt = target_map[name]
        if nxt not in data.get("modes", {nxt: True}):
            continue
        changes.append((name, cfg_path, cur, nxt, data))

    mode_label = "APPLIED" if args.apply else "DRY-RUN"
    print(f"Profile '{args.preset}' [{mode_label}]:")
    for name, cfg_path, cur, nxt, data in changes:
        mark = "==" if cur == nxt else "->"
        print(f"  {name}: {cur} {mark} {nxt}")
        if args.apply and cur != nxt:
            data["mode"] = nxt
            tmp = cfg_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.write("\n")
            os.replace(tmp, cfg_path)
    if not args.apply:
        print("Pass --apply to write changes.")
    return 0


def _ignore_copy(_src, names):
    return [n for n in names if n in SKIP_COPY_DIRS or n.endswith(".pyc")]


def _adapt_mcp_python(dst_dir, mcp_python):
    mcp_path = os.path.join(dst_dir, "mcp_config.json")
    if not mcp_python or not os.path.isfile(mcp_path):
        return
    try:
        data = read_json_safe(mcp_path)
    except Exception:
        return
    servers = data.get("mcpServers")
    if not isinstance(servers, dict):
        return
    changed = False
    for srv in servers.values():
        if isinstance(srv, dict) and srv.get("command") == "python3":
            srv["command"] = mcp_python
            changed = True
    if changed:
        with open(mcp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")


def _default_mcp_python(arg_val):
    if arg_val:
        return arg_val
    if os.name == "nt":
        p3 = shutil.which("python3")
        if not p3 or "WindowsApps" in p3:
            return "python"
    return None


def cmd_sync(args, cfg):
    plugins = [p for p in discover_plugins(args.source) if not p["is_root"]]
    if args.plugins:
        wanted = set(args.plugins)
        plugins = [p for p in plugins if p["name"] in wanted]
    target = os.path.abspath(os.path.expanduser(args.target))
    mcp_py = _default_mcp_python(args.mcp_python)
    preserve_cfg = not args.overwrite_config
    mode_label = "APPLIED" if args.apply else "DRY-RUN"
    print(f"Sync [{mode_label}] -> {target} (root theme & unrelated plugins untouched):")
    for p in plugins:
        dst = os.path.join(target, p["name"])
        exists = os.path.exists(dst)
        if exists and args.skip_existing:
            print(f"  skip {p['name']} (already exists at {dst})")
            continue
        note = " [keep config.json]" if (exists and preserve_cfg and os.path.isfile(os.path.join(dst, "config.json"))) else ""
        print(f"  copy {p['name']} -> {dst}{note}")
        if args.apply:
            os.makedirs(target, exist_ok=True)
            saved_cfg = None
            dst_cfg = os.path.join(dst, "config.json")
            if exists and preserve_cfg and os.path.isfile(dst_cfg):
                with open(dst_cfg, "rb") as f:
                    saved_cfg = f.read()
            if exists:
                shutil.rmtree(dst)
            shutil.copytree(p["dir"], dst, ignore=_ignore_copy)
            if saved_cfg is not None:
                with open(dst_cfg, "wb") as f:
                    f.write(saved_cfg)
            _adapt_mcp_python(dst, mcp_py)
    if not args.apply:
        print("Pass --apply to copy files (source directory is never modified).")
    return 0


def main(argv=None):
    cfg = load_config()
    p = argparse.ArgumentParser(prog="plugin_hub.py")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_doc = sub.add_parser("doctor")
    p_doc.add_argument("--root", default=os.path.dirname(ROOT))
    p_doc.add_argument("--bench", action="store_true")

    p_rep = sub.add_parser("report")
    p_rep.add_argument("--root", default=os.path.dirname(ROOT))
    p_rep.add_argument("--data-root", default=None)
    p_rep.add_argument("--json", action="store_true")
    p_rep.add_argument("--html", default=None)

    p_pro = sub.add_parser("profile")
    p_pro.add_argument("preset")
    p_pro.add_argument("--root", default=os.path.dirname(ROOT))
    p_pro.add_argument("--apply", action="store_true")

    p_syn = sub.add_parser("sync")
    p_syn.add_argument("--source", default=os.path.dirname(ROOT))
    p_syn.add_argument("--target", required=True)
    p_syn.add_argument("--plugins", nargs="*")
    p_syn.add_argument("--skip-existing", action="store_true",
                       help="Do not overwrite plugin directories that already exist in target")
    p_syn.add_argument("--overwrite-config", action="store_true",
                       help="Overwrite existing config.json in target (default preserves user config.json)")
    p_syn.add_argument("--mcp-python", default=None,
                       help="Override 'python3' command in copied mcp_config.json (auto-falls back to 'python' on Windows)")
    p_syn.add_argument("--apply", action="store_true")

    args = p.parse_args(argv)
    if args.cmd == "doctor":
        return cmd_doctor(args, cfg)
    if args.cmd == "report":
        return cmd_report(args, cfg)
    if args.cmd == "profile":
        return cmd_profile(args, cfg)
    if args.cmd == "sync":
        return cmd_sync(args, cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
