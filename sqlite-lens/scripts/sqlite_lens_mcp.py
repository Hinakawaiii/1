#!/usr/bin/env python3
"""sqlite-lens: strictly read-only SQLite & JSONL inspection MCP server + CLI."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

ROOT = os.environ.get("PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULTS = {
    "default_limit": 50,
    "max_limit": 200,
    "max_cell_chars": 200,
    "default_jsonl_max_lines": 5000,
    "max_jsonl_bytes": 50 * 1024 * 1024,
}

READONLY_START_RE = re.compile(r"^\s*(?:SELECT|WITH|EXPLAIN)\b", re.IGNORECASE)
SAFE_PRAGMA_RE = re.compile(r"^\s*PRAGMA\s+(?:table_info|index_list|foreign_key_list|database_list)\b", re.IGNORECASE)
WRITE_KEYWORD_RE = re.compile(r"\b(?:INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|ATTACH|DETACH|VACUUM|REINDEX)\b", re.IGNORECASE)


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return cfg


def open_ro(path):
    p = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(p):
        raise FileNotFoundError(f"Database file not found: {path}")
    uri = Path(p).as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    conn.execute("PRAGMA query_only = ON;")
    return p, conn


def _clip_cell(val, max_chars):
    if val is None:
        return "NULL"
    if isinstance(val, (bytes, bytearray)):
        return f"<bytes:{len(val)}>"
    s = str(val).replace("\n", "\\n")
    return s[:max_chars] + ("..." if len(s) > max_chars else "")


def _quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def tool_inspect_schema(args, cfg):
    p, conn = open_ro(args.get("path", ""))
    try:
        cur = conn.cursor()
        tables = cur.execute(
            "SELECT name, type FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' ORDER BY type, name"
        ).fetchall()
        if not tables:
            return f"SQLite: {p}\n(no user tables or views)"
        out = [f"SQLite: {p} ({len(tables)} objects)"]
        for name, typ in tables:
            qname = _quote_ident(name)
            try:
                cnt = cur.execute(f"SELECT COUNT(*) FROM {qname}").fetchone()[0]
            except Exception:
                cnt = "?"
            cols = cur.execute(f"PRAGMA table_info({qname})").fetchall()
            col_desc = ", ".join(
                f"{c[1]}:{c[2] or 'ANY'}{'*' if c[5] else ''}" for c in cols
            )
            idxs = cur.execute(f"PRAGMA index_list({qname})").fetchall()
            idx_desc = f" | indexes={len(idxs)}" if idxs else ""
            out.append(f"- [{typ}] {name} (rows={cnt}{idx_desc}): {col_desc}")
        return "\n".join(out)
    finally:
        conn.close()


def validate_readonly_sql(sql):
    s = (sql or "").strip()
    if s.endswith(";"):
        s = s[:-1].strip()
    if not s:
        raise ValueError("SQL query must be non-empty")
    # Strip single/double quoted literals before checking semicolons or mutating verbs
    stripped = re.sub(r"'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"", "''", s)
    if ";" in stripped:
        raise ValueError("Multiple SQL statements are not allowed")
    if WRITE_KEYWORD_RE.search(stripped):
        raise ValueError("Write/DDL SQL keywords are forbidden in read-only mode")
    if not (READONLY_START_RE.match(stripped) or SAFE_PRAGMA_RE.match(stripped)):
        raise ValueError("Only SELECT, WITH, EXPLAIN, or read-only PRAGMA statements are allowed")
    return s


def tool_query_readonly(args, cfg):
    sql = validate_readonly_sql(args.get("sql", ""))
    limit = min(
        int(args.get("limit") or cfg.get("default_limit", 50)),
        int(cfg.get("max_limit", 200)),
    )
    max_cell = int(cfg.get("max_cell_chars", 200))
    p, conn = open_ro(args.get("path", ""))
    try:
        cur = conn.execute(sql)
        cols = [d[0] for d in (cur.description or [])]
        rows = cur.fetchmany(limit + 1)
        more = len(rows) > limit
        rows = rows[:limit]
        out = [f"Query on {p} -> {len(rows)} row(s){' (truncated at limit)' if more else ''}"]
        if cols:
            out.append(" | ".join(cols))
            out.append("-" * min(80, len(out[-1])))
        for row in rows:
            out.append(" | ".join(_clip_cell(v, max_cell) for v in row))
        return "\n".join(out)
    finally:
        conn.close()


def tool_summarize_jsonl(args, cfg):
    p = os.path.abspath(os.path.expanduser(args.get("path", "")))
    if not os.path.isfile(p):
        raise FileNotFoundError(f"JSONL file not found: {args.get('path', '')}")
    cap_bytes = int(cfg.get("max_jsonl_bytes", 50 * 1024 * 1024))
    sz = os.path.getsize(p)
    if sz > cap_bytes:
        raise ValueError(f"File exceeds max_jsonl_bytes ({sz} > {cap_bytes})")

    max_lines = int(args.get("max_lines") or cfg.get("default_jsonl_max_lines", 5000))
    sample_rows = int(args.get("sample_rows") if args.get("sample_rows") is not None else 3)
    max_cell = int(cfg.get("max_cell_chars", 200))

    total = 0
    valid = 0
    invalid = 0
    key_counts = Counter()
    key_types = {}
    samples = []

    with open(p, encoding="utf-8", errors="replace") as f:
        for line in f:
            if total >= max_lines:
                break
            s = line.strip()
            if not s:
                continue
            total += 1
            try:
                obj = json.loads(s)
            except Exception:
                invalid += 1
                continue
            valid += 1
            if isinstance(obj, dict):
                for k, v in obj.items():
                    key_counts[k] += 1
                    key_types.setdefault(k, set()).add(type(v).__name__)
            if len(samples) < sample_rows:
                samples.append(_clip_cell(json.dumps(obj, ensure_ascii=False), max_cell))

    out = [f"JSONL: {p} ({sz} bytes, scanned={total}, valid={valid}, invalid={invalid})"]
    if key_counts:
        out.append("Keys:")
        for k, cnt in key_counts.most_common(30):
            ts = "/".join(sorted(key_types[k]))
            out.append(f"  - {k} ({ts}): {cnt}/{valid}")
    if samples:
        out.append("Samples:")
        for idx, sm in enumerate(samples, 1):
            out.append(f"  {idx}. {sm}")
    return "\n".join(out)


TOOL_SCHEMAS = [
    {
        "name": "inspect_schema",
        "description": "Inspect tables, views, row counts, columns, primary keys, and indexes of a SQLite file in read-only mode.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
    {
        "name": "query_readonly",
        "description": "Run a single bounded read-only SELECT/WITH/EXPLAIN query on a SQLite file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "sql": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["path", "sql"],
        },
    },
    {
        "name": "summarize_jsonl",
        "description": "Summarize field coverage, types, and sample lines of a JSONL file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "max_lines": {"type": "integer"},
                "sample_rows": {"type": "integer"},
            },
            "required": ["path"],
        },
    },
]

TOOL_HANDLERS = {
    "inspect_schema": tool_inspect_schema,
    "query_readonly": tool_query_readonly,
    "summarize_jsonl": tool_summarize_jsonl,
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
                "serverInfo": {"name": "sqlite-lens", "version": "0.1.0"},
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
    p = argparse.ArgumentParser(prog="sqlite_lens_mcp.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("schema")
    p1.add_argument("path")
    p2 = sub.add_parser("query")
    p2.add_argument("path")
    p2.add_argument("sql")
    p2.add_argument("--limit", type=int, default=50)
    p3 = sub.add_parser("jsonl")
    p3.add_argument("path")
    a = p.parse_args()
    if a.cmd == "schema":
        print(tool_inspect_schema({"path": a.path}, cfg))
    elif a.cmd == "query":
        print(tool_query_readonly({"path": a.path, "sql": a.sql, "limit": a.limit}, cfg))
    elif a.cmd == "jsonl":
        print(tool_summarize_jsonl({"path": a.path}, cfg))


if __name__ == "__main__":
    main()
