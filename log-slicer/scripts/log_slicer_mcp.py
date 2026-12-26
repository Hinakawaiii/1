#!/usr/bin/env python3
"""log-slicer: zero-dependency log/traceback compression MCP server + CLI."""
import argparse
import json
import os
import re
import sys

ROOT = os.environ.get("PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULTS = {
    "max_file_bytes": 20 * 1024 * 1024,
    "default_max_blocks": 10,
    "default_context_lines": 3,
    "default_max_groups": 8,
    "default_max_hits": 5,
    "noise_frame_markers": [
        "site-packages", "dist-packages", "node_modules",
        "/usr/lib/python", "\\Python3", "importlib._bootstrap",
    ],
}

ERROR_LINE_RE = re.compile(
    r"(?i)(?:\b(?:ERROR|FATAL|CRITICAL|Exception|Traceback|FAILED|panic:|SyntaxError|AssertionError)\b"
    r"|error\s+TS\d+:|exit\s+(?:code|status)\s+[1-9]\d*)"
)
PY_TB_START_RE = re.compile(r"^Traceback \(most recent call last\):\s*$")
PY_FRAME_RE = re.compile(r'^\s+File\s+"([^"]+)",\s+line\s+\d+')
JS_FRAME_RE = re.compile(r"^\s+at\s+.+\(([^)]+):\d+:\d+\)\s*$|^\s+at\s+([^:\s]+):\d+:\d+")
EXC_LINE_RE = re.compile(r"^[A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt|Warning)\b.*")


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return cfg


def read_log_lines(path, cfg):
    p = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(p):
        raise FileNotFoundError(f"Log file not found: {path}")
    size = os.path.getsize(p)
    cap = int(cfg.get("max_file_bytes", 20 * 1024 * 1024))
    if size > cap:
        raise ValueError(f"Log exceeds max_file_bytes ({size} > {cap}): {path}")
    with open(p, encoding="utf-8", errors="replace") as f:
        return p, f.read().splitlines()


def _is_noise_frame(line, markers):
    low = line.lower()
    return any(m.lower() in low for m in markers)


def _fold_frames(lines, markers, fold_noise):
    if not fold_noise:
        return lines
    out = []
    skipped = 0
    for i, line in enumerate(lines):
        is_frame = bool(PY_FRAME_RE.match(line) or JS_FRAME_RE.match(line))
        if is_frame and _is_noise_frame(line, markers):
            skipped += 1
            continue
        # Also skip the indented source line right after a skipped Python frame
        if skipped > 0 and line.startswith("    ") and not PY_FRAME_RE.match(line) and i > 0 and PY_FRAME_RE.match(lines[i - 1]):
            continue
        if skipped:
            out.append(f"  ... ({skipped} framework/library frame(s) folded)")
            skipped = 0
        out.append(line)
    if skipped:
        out.append(f"  ... ({skipped} framework/library frame(s) folded)")
    return out


def tool_group_tracebacks(args, cfg):
    p, lines = read_log_lines(args.get("path", ""), cfg)
    max_groups = int(args.get("max_groups") or cfg.get("default_max_groups", 8))
    fold_noise = bool(args.get("fold_noise", True))
    markers = cfg.get("noise_frame_markers", [])

    blocks = []
    i = 0
    n = len(lines)
    while i < n:
        if PY_TB_START_RE.match(lines[i]):
            start = i
            j = i + 1
            while j < n and (lines[j].startswith(" ") or lines[j].startswith("\t") or lines[j] == ""):
                j += 1
            if j < n:
                j += 1  # include exception line
            blocks.append((start + 1, lines[start:j]))
            i = j
        elif EXC_LINE_RE.match(lines[i]) and i + 1 < n and JS_FRAME_RE.match(lines[i + 1]):
            start = i
            j = i + 1
            while j < n and JS_FRAME_RE.match(lines[j]):
                j += 1
            blocks.append((start + 1, lines[start:j]))
            i = j
        else:
            i += 1

    if not blocks:
        return f"No tracebacks detected in {p} ({n} lines)."

    groups = {}
    order = []
    for line_no, blk in blocks:
        # Signature: exception line (normalized numbers) + first non-noise frame
        non_empty = [l for l in blk if l.strip()]
        exc_line = non_empty[-1] if PY_TB_START_RE.match(blk[0]) else non_empty[0]
        norm_exc = re.sub(r"\b\d+\b", "<N>", exc_line.strip())
        key = norm_exc[:160]
        if key not in groups:
            groups[key] = {"count": 0, "first_line": line_no, "last_line": line_no, "sample": blk}
            order.append(key)
        groups[key]["count"] += 1
        groups[key]["last_line"] = line_no

    order.sort(key=lambda k: (-groups[k]["count"], groups[k]["first_line"]))
    out = [f"Tracebacks in {p}: {len(blocks)} total, {len(order)} unique groups ({n} lines)"]
    for idx, k in enumerate(order[:max_groups], 1):
        g = groups[k]
        folded = _fold_frames(g["sample"], markers, fold_noise)
        out.append(f"\n[{idx}] x{g['count']} (first L{g['first_line']}, last L{g['last_line']}):")
        out.extend(folded[:25])
        if len(folded) > 25:
            out.append(f"... ({len(folded) - 25} lines clipped)")
    if len(order) > max_groups:
        out.append(f"\n... ({len(order) - max_groups} more traceback groups omitted)")
    return "\n".join(out)


def tool_tail_errors(args, cfg):
    p, lines = read_log_lines(args.get("path", ""), cfg)
    max_blocks = int(args.get("max_blocks") or cfg.get("default_max_blocks", 10))
    ctx = int(args.get("context_lines") if args.get("context_lines") is not None else cfg.get("default_context_lines", 3))
    n = len(lines)

    seen_sigs = set()
    blocks = []
    idx = n - 1
    while idx >= 0 and len(blocks) < max_blocks:
        line = lines[idx]
        if ERROR_LINE_RE.search(line):
            sig = re.sub(r"\b\d+\b", "<N>", line.strip())[:140]
            if sig not in seen_sigs:
                seen_sigs.add(sig)
                s = max(0, idx - ctx)
                e = min(n - 1, idx + ctx)
                snippet = [f"{ln + 1:5d}: {lines[ln]}" for ln in range(s, e + 1)]
                blocks.append((idx + 1, snippet))
                idx = s - 1
                continue
        idx -= 1

    if not blocks:
        return f"No error markers found in {p} ({n} lines)."

    blocks.reverse()
    out = [f"Unique error blocks near tail of {p} (showing {len(blocks)}, {n} lines total):"]
    for ln, snip in blocks:
        out.append(f"\n--- Error @ L{ln} ---")
        out.extend(snip)
    return "\n".join(out)


def tool_log_window(args, cfg):
    p, lines = read_log_lines(args.get("path", ""), cfg)
    pattern = args.get("pattern") or ""
    if not pattern:
        raise ValueError("pattern must be non-empty")
    before = int(args.get("before") if args.get("before") is not None else 5)
    after = int(args.get("after") if args.get("after") is not None else 15)
    max_hits = int(args.get("max_hits") or cfg.get("default_max_hits", 5))
    rx = re.compile(pattern, re.IGNORECASE)

    n = len(lines)
    hits = []
    i = 0
    while i < n and len(hits) < max_hits:
        if rx.search(lines[i]):
            s = max(0, i - before)
            e = min(n - 1, i + after)
            hits.append((i + 1, s, e))
            i = e + 1
        else:
            i += 1
    if not hits:
        return f"Pattern '{pattern}' not found in {p} ({n} lines)."

    out = [f"Matches for /{pattern}/i in {p} ({len(hits)} windows shown, {n} lines total):"]
    for ln, s, e in hits:
        out.append(f"\n--- Match @ L{ln} (L{s + 1}-L{e + 1}) ---")
        for k in range(s, e + 1):
            mark = ">" if k + 1 == ln else " "
            out.append(f"{mark}{k + 1:5d}: {lines[k]}")
    return "\n".join(out)


TOOL_SCHEMAS = [
    {
        "name": "group_tracebacks",
        "description": "Cluster repeated tracebacks in a log file by normalized exception signature and fold framework/library frames.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "max_groups": {"type": "integer"},
                "fold_noise": {"type": "boolean"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "tail_errors",
        "description": "Extract deduplicated error blocks with small context windows from the tail of a log file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "max_blocks": {"type": "integer"},
                "context_lines": {"type": "integer"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "log_window",
        "description": "Search a regex pattern in a log file and return bounded before/after line windows.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "pattern": {"type": "string"},
                "before": {"type": "integer"},
                "after": {"type": "integer"},
                "max_hits": {"type": "integer"},
            },
            "required": ["path", "pattern"],
        },
    },
]

TOOL_HANDLERS = {
    "group_tracebacks": tool_group_tracebacks,
    "tail_errors": tool_tail_errors,
    "log_window": tool_log_window,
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
                "serverInfo": {"name": "log-slicer", "version": "0.1.0"},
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
    p = argparse.ArgumentParser(prog="log_slicer_mcp.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("tracebacks")
    p1.add_argument("path")
    p2 = sub.add_parser("errors")
    p2.add_argument("path")
    p3 = sub.add_parser("window")
    p3.add_argument("path")
    p3.add_argument("pattern")
    a = p.parse_args()
    if a.cmd == "tracebacks":
        print(tool_group_tracebacks({"path": a.path}, cfg))
    elif a.cmd == "errors":
        print(tool_tail_errors({"path": a.path}, cfg))
    elif a.cmd == "window":
        print(tool_log_window({"path": a.path, "pattern": a.pattern}, cfg))


if __name__ == "__main__":
    main()
