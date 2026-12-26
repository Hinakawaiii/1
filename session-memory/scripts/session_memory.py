#!/usr/bin/env python3
"""session-memory hook + CLI entrypoint (stdlib only, fail-open in hook mode).

Hook mode (no CLI subcommand; reads JSON on stdin):
  SessionStart -> inject compact cross-session handoff pointer/preview (if fresh)
                  and concise workspace notes index, capped to max_inject_chars.
  Stop         -> if <artifactDirectoryPath>/scratch/handoff.md exists, mirror
                  it under $PLUGIN_DATA/handoffs/<workspace_key>.{json,md} so a
                  brand-new conversation in the same workspace can resume it.

CLI mode (`remember`, `list`, `forget`, `show-handoff`):
  Manage workspace-scoped durable notes and bridged handoffs.
"""
import argparse
import hashlib
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_METRICS_BYTES = 1_000_000

DEFAULTS = {
    "mode": "balanced",
    "modes": {
        "balanced": {"inject_handoff": True, "inject_notes": True, "save_handoff": True},
    },
    "handoff_ttl_hours": 72,
    "max_handoff_chars": 2400,
    "max_handoff_preview_chars": 800,
    "max_notes_stored": 30,
    "max_notes_inject": 10,
    "max_inject_chars": 1400,
    "metrics": True,
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    mode = os.environ.get("SESSION_MEMORY_MODE") or cfg.get("mode", "balanced")
    off = {"inject_handoff": False, "inject_notes": False, "save_handoff": False}
    cfg["_m"] = cfg.get("modes", {}).get(mode, off)
    return cfg


def data_dir():
    return os.environ.get("PLUGIN_DATA") or os.path.join(ROOT, ".data")


def workspace_key(paths):
    normed = sorted({os.path.normpath(os.path.abspath(p)).replace("\\", "/") for p in paths if p})
    if not normed:
        normed = ["default"]
    blob = "\n".join(normed)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:12]


def payload_workspace_key(payload):
    paths = payload.get("workspacePaths") or []
    if not paths and payload.get("cwd"):
        paths = [payload["cwd"]]
    return workspace_key(paths)


def atomic_write_text(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(content)
    os.replace(tmp, path)


def atomic_write_json(path, obj):
    atomic_write_text(path, json.dumps(obj, ensure_ascii=False, indent=2))


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def handoff_paths(wkey):
    base = os.path.join(data_dir(), "handoffs")
    return os.path.join(base, wkey + ".json"), os.path.join(base, wkey + ".md")


def notes_path(wkey):
    return os.path.join(data_dir(), "notes", wkey + ".json")


def append_metric(rec):
    d = data_dir()
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "metrics.jsonl")
    try:
        if os.path.getsize(p) > MAX_METRICS_BYTES:
            os.replace(p, p + ".1")
    except OSError:
        pass
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def on_session_start(payload, cfg):
    m = cfg["_m"]
    if not (m.get("inject_handoff") or m.get("inject_notes")):
        return {}

    wkey = payload_workspace_key(payload)
    cid = payload.get("conversationId", "")
    parts = []
    injected_handoff = False
    injected_notes = 0

    if m.get("inject_handoff"):
        hjson, hmd = handoff_paths(wkey)
        meta = read_json(hjson, {})
        if meta and meta.get("conversationId") != cid:
            age_hours = (time.time() - float(meta.get("ts", 0))) / 3600.0
            if age_hours <= float(cfg.get("handoff_ttl_hours", 72)):
                content = (meta.get("content") or "").strip()
                if content:
                    cap = int(cfg.get("max_handoff_preview_chars", 800))
                    preview = content[:cap] + ("..." if len(content) > cap else "")
                    parts.append(f"上轮交接摘要（完整文件: {hmd}）：\n{preview}")
                    injected_handoff = True

    if m.get("inject_notes"):
        notes = read_json(notes_path(wkey), [])
        if isinstance(notes, list) and notes:
            limit = int(cfg.get("max_notes_inject", 10))
            picked = notes[-limit:]
            lines = [f"- [{n.get('category', 'note')}] {n.get('text', '')}" for n in picked if n.get("text")]
            if lines:
                parts.append("项目备忘：\n" + "\n".join(lines))
                injected_notes = len(lines)

    if not parts:
        return {}

    body = "[session-memory] 已加载跨会话上下文：\n" + "\n\n".join(parts)
    max_chars = int(cfg.get("max_inject_chars", 1400))
    if len(body) > max_chars:
        body = body[:max_chars - 3] + "..."

    if cfg.get("metrics", True):
        try:
            append_metric({
                "ts": int(time.time()),
                "conversationId": cid,
                "event": "SessionStart",
                "injected_handoff": injected_handoff,
                "injected_notes": injected_notes,
                "saved_handoff": False,
            })
        except Exception:
            pass

    return {"injectSteps": [{"systemMessage": {"systemMessage": body}}]}


def on_stop(payload, cfg):
    m = cfg["_m"]
    saved = False
    if m.get("save_handoff"):
        art = payload.get("artifactDirectoryPath")
        if art:
            src = os.path.join(art, "scratch", "handoff.md")
            if os.path.isfile(src):
                try:
                    with open(src, encoding="utf-8") as f:
                        content = f.read().strip()
                    if content:
                        cap = int(cfg.get("max_handoff_chars", 2400))
                        clipped = content[:cap]
                        sha = hashlib.sha1(clipped.encode("utf-8")).hexdigest()[:12]
                        wkey = payload_workspace_key(payload)
                        hjson, hmd = handoff_paths(wkey)
                        prev = read_json(hjson, {})
                        if prev.get("sha1") != sha or prev.get("conversationId") != payload.get("conversationId", ""):
                            atomic_write_text(hmd, clipped + "\n")
                            atomic_write_json(hjson, {
                                "ts": int(time.time()),
                                "conversationId": payload.get("conversationId", ""),
                                "source_path": src,
                                "sha1": sha,
                                "content": clipped,
                            })
                            saved = True
                except Exception:
                    pass

    if cfg.get("metrics", True) and saved:
        try:
            append_metric({
                "ts": int(time.time()),
                "conversationId": payload.get("conversationId", ""),
                "event": "Stop",
                "injected_handoff": False,
                "injected_notes": 0,
                "saved_handoff": True,
            })
        except Exception:
            pass
    return {}


HANDLERS = {
    "SessionStart": on_session_start,
    "Stop": on_stop,
}


# ---------- CLI helpers ----------

def cli_remember(args, cfg):
    wkey = workspace_key(args.workspace or [os.getcwd()])
    np = notes_path(wkey)
    notes = read_json(np, [])
    if not isinstance(notes, list):
        notes = []
    text = " ".join(args.text.split()).strip()
    if not text:
        print("Empty note ignored.")
        return 0
    # Deduplicate identical text, move refreshed item to the end
    notes = [n for n in notes if n.get("text") != text]
    notes.append({"ts": int(time.time()), "category": args.category, "text": text})
    cap = int(cfg.get("max_notes_stored", 30))
    if len(notes) > cap:
        notes = notes[-cap:]
    atomic_write_json(np, notes)
    print(f"Saved note ({len(notes)} total) for workspace {wkey}.")
    return 0


def cli_list(args, cfg):
    wkey = workspace_key(args.workspace or [os.getcwd()])
    notes = read_json(notes_path(wkey), [])
    hjson, hmd = handoff_paths(wkey)
    meta = read_json(hjson, {})
    print(f"Workspace key: {wkey}")
    print(f"Notes ({len(notes)}):")
    for idx, n in enumerate(notes, 1):
        print(f"  {idx}. [{n.get('category', 'note')}] {n.get('text', '')}")
    if meta:
        print(f"Latest handoff: {hmd} (from {meta.get('conversationId', '?')})")
    else:
        print("Latest handoff: none")
    return 0


def cli_forget(args, cfg):
    wkey = workspace_key(args.workspace or [os.getcwd()])
    if args.clear_handoff:
        for p in handoff_paths(wkey):
            if os.path.exists(p):
                os.remove(p)
        print(f"Cleared handoff for workspace {wkey}.")
    if args.index is not None:
        np = notes_path(wkey)
        notes = read_json(np, [])
        if 1 <= args.index <= len(notes):
            removed = notes.pop(args.index - 1)
            atomic_write_json(np, notes)
            print(f"Removed note #{args.index}: {removed.get('text', '')}")
        else:
            print(f"Note index {args.index} out of range (1..{len(notes)}).")
            return 1
    return 0


def cli_show_handoff(args, cfg):
    wkey = workspace_key(args.workspace or [os.getcwd()])
    _, hmd = handoff_paths(wkey)
    if not os.path.isfile(hmd):
        print("No saved handoff for this workspace.")
        return 0
    with open(hmd, encoding="utf-8") as f:
        print(f.read())
    return 0


def run_cli(argv):
    cfg = load_config()
    p = argparse.ArgumentParser(prog="session_memory.py")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_rem = sub.add_parser("remember")
    p_rem.add_argument("--workspace", action="append")
    p_rem.add_argument("--category", default="note", choices=["cmd", "pitfall", "convention", "note"])
    p_rem.add_argument("--text", required=True)

    p_list = sub.add_parser("list")
    p_list.add_argument("--workspace", action="append")

    p_fgt = sub.add_parser("forget")
    p_fgt.add_argument("--workspace", action="append")
    p_fgt.add_argument("--index", type=int)
    p_fgt.add_argument("--clear-handoff", action="store_true")

    p_sh = sub.add_parser("show-handoff")
    p_sh.add_argument("--workspace", action="append")

    args = p.parse_args(argv)
    if args.cmd == "remember":
        return cli_remember(args, cfg)
    if args.cmd == "list":
        return cli_list(args, cfg)
    if args.cmd == "forget":
        return cli_forget(args, cfg)
    if args.cmd == "show-handoff":
        return cli_show_handoff(args, cfg)
    return 0


def main():
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) > 1:
        sys.exit(run_cli(sys.argv[1:]))
    try:
        payload = json.load(sys.stdin)
        cfg = load_config()
        h = HANDLERS.get(payload.get("hookEventName"))
        out = h(payload, cfg) if h else {}
    except Exception:
        out = {}
    sys.stdout.write(json.dumps(out))


if __name__ == "__main__":
    main()
