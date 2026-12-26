#!/usr/bin/env python3
"""code-outline: zero-dependency MCP stdio server + CLI (stdlib only).

Exposes 3 MCP tools:
  - get_outline(path, max_symbols=120)
  - read_symbol(path, symbol, max_lines=200)
  - search_symbols(directory, query, max_results=40)

Supports Python via `ast` (exact class/method/function ranges & signatures),
plus lightweight outline parsing for JS/TS, Go, Rust, Java, C/C++, Markdown,
and JSON.
"""
import argparse
import ast
import json
import os
import re
import sys

ROOT = os.environ.get("PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULTS = {
    "max_file_bytes": 1_048_576,
    "default_max_symbols": 120,
    "default_max_lines": 200,
    "default_max_results": 40,
    "skip_dirs": [
        ".git", "node_modules", ".venv", "venv", "__pycache__",
        ".pytest_cache", ".data", "dist", "build", "target",
    ],
}


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except Exception:
        pass
    return cfg


def read_text_file(path, cfg):
    p = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(p):
        raise FileNotFoundError(f"File not found: {path}")
    size = os.path.getsize(p)
    cap = int(cfg.get("max_file_bytes", 1_048_576))
    if size > cap:
        raise ValueError(f"File exceeds max_file_bytes ({size} > {cap}): {path}")
    with open(p, "rb") as f:
        raw = f.read()
    if b"\x00" in raw:
        raise ValueError(f"Binary file skipped: {path}")
    return p, raw.decode("utf-8", errors="replace")


# ---------- Python AST outline ----------

def _py_sig(node):
    if isinstance(node, ast.ClassDef):
        bases = ", ".join(ast.unparse(b) for b in node.bases) if hasattr(ast, "unparse") else ""
        return f"class {node.name}({bases})" if bases else f"class {node.name}"
    prefix = "async def " if isinstance(node, ast.AsyncFunctionDef) else "def "
    if hasattr(ast, "unparse"):
        args = ast.unparse(node.args)
        ret = f" -> {ast.unparse(node.returns)}" if node.returns else ""
        return f"{prefix}{node.name}({args}){ret}"
    return f"{prefix}{node.name}(...)"


def _py_doc(node):
    doc = ast.get_docstring(node, clean=True) or ""
    first = doc.splitlines()[0].strip() if doc else ""
    return first[:80]


def parse_python_outline(src):
    tree = ast.parse(src)
    items = []

    def visit(body, parent=None, depth=0):
        for node in body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "class" if isinstance(node, ast.ClassDef) else ("method" if parent else "function")
                qual = f"{parent}.{node.name}" if parent else node.name
                start = getattr(node, "lineno", 1)
                if getattr(node, "decorator_list", None):
                    start = min([start] + [getattr(d, "lineno", start) for d in node.decorator_list])
                end = getattr(node, "end_lineno", start)
                items.append({
                    "kind": kind,
                    "name": node.name,
                    "qualname": qual,
                    "signature": _py_sig(node),
                    "start": start,
                    "end": end,
                    "depth": depth,
                    "doc": _py_doc(node),
                })
                if isinstance(node, ast.ClassDef):
                    visit(node.body, parent=qual, depth=depth + 1)

    visit(tree.body)
    return items


# ---------- Generic / Regex outlines ----------

BRACE_PATTERNS = {
    ".js": [
        ("class", re.compile(r"^\s*(?:export\s+(?:default\s+)?)?class\s+([A-Za-z_$][\w$]*)")),
        ("function", re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*\(")),
        ("function", re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>")),
    ],
    ".ts": [
        ("interface", re.compile(r"^\s*(?:export\s+)?(?:interface|type|enum)\s+([A-Za-z_$][\w$]*)")),
        ("class", re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)")),
        ("function", re.compile(r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*[<(]")),
        ("function", re.compile(r"^\s*(?:export\s+)?(?:const|let)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>")),
    ],
    ".go": [
        ("type", re.compile(r"^\s*type\s+([A-Za-z_]\w*)\s+(?:struct|interface)\b")),
        ("method", re.compile(r"^\s*func\s+\(([^)]+)\)\s*([A-Za-z_]\w*)\s*\(")),
        ("function", re.compile(r"^\s*func\s+([A-Za-z_]\w*)\s*[(\[]")),
    ],
    ".rs": [
        ("type", re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:struct|enum|trait|impl)\s+([A-Za-z_]\w*)")),
        ("function", re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:unsafe\s+)?fn\s+([A-Za-z_]\w*)")),
    ],
    ".java": [
        ("class", re.compile(r"^\s*(?:public|private|protected)?\s*(?:abstract|final|static)?\s*(?:class|interface|enum)\s+([A-Za-z_]\w*)")),
    ],
    ".c": [
        ("type", re.compile(r"^\s*(?:typedef\s+)?(?:struct|enum|union)\s+([A-Za-z_]\w*)")),
        ("function", re.compile(r"^[A-Za-z_][\w\s\*]+\b([A-Za-z_]\w*)\s*\([^;]*\)\s*\{?\s*$")),
    ],
}
BRACE_PATTERNS[".jsx"] = BRACE_PATTERNS[".js"]
BRACE_PATTERNS[".tsx"] = BRACE_PATTERNS[".ts"]
BRACE_PATTERNS[".cpp"] = BRACE_PATTERNS[".c"]
BRACE_PATTERNS[".h"] = BRACE_PATTERNS[".c"]
BRACE_PATTERNS[".hpp"] = BRACE_PATTERNS[".c"]


def _brace_end(lines, start_idx):
    depth = 0
    seen_open = False
    for idx in range(start_idx, len(lines)):
        line = lines[idx]
        for ch in line:
            if ch == "{":
                depth += 1
                seen_open = True
            elif ch == "}":
                depth -= 1
                if seen_open and depth <= 0:
                    return idx + 1
        if idx == start_idx and not seen_open and line.rstrip().endswith(";"):
            return idx + 1
    return start_idx + 1


def parse_brace_outline(src, ext):
    lines = src.splitlines()
    pats = BRACE_PATTERNS.get(ext, [])
    items = []
    for idx, line in enumerate(lines):
        for kind, rx in pats:
            m = rx.match(line)
            if not m:
                continue
            if ext == ".go" and kind == "method":
                recv = m.group(1).strip().split()[-1].lstrip("*")
                name = m.group(2)
                qual = f"{recv}.{name}"
            else:
                name = m.group(1)
                qual = name
            end = _brace_end(lines, idx)
            items.append({
                "kind": kind,
                "name": name,
                "qualname": qual,
                "signature": line.strip()[:120],
                "start": idx + 1,
                "end": end,
                "depth": 0,
                "doc": "",
            })
            break
    return items


def parse_markdown_outline(src):
    items = []
    in_fence = False
    lines = src.splitlines()
    for idx, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = re.match(r"^(#{1,4})\s+(.+?)\s*$", line)
        if m:
            lvl = len(m.group(1))
            title = m.group(2)
            items.append({
                "kind": f"h{lvl}",
                "name": title,
                "qualname": title,
                "signature": line.strip()[:120],
                "start": idx + 1,
                "end": idx + 1,
                "depth": lvl - 1,
                "doc": "",
            })
    for i in range(len(items)):
        nxt = items[i + 1]["start"] - 1 if i + 1 < len(items) else len(lines)
        items[i]["end"] = max(items[i]["start"], nxt)
    return items


def parse_json_outline(src):
    data = json.loads(src)
    if not isinstance(data, dict):
        return []
    lines = src.splitlines()
    items = []
    for k in data:
        pat = re.compile(r'^\s*"' + re.escape(str(k)) + r'"\s*:')
        line_no = next((i + 1 for i, l in enumerate(lines) if pat.match(l)), 1)
        items.append({
            "kind": "key",
            "name": str(k),
            "qualname": str(k),
            "signature": f'"{k}"',
            "start": line_no,
            "end": line_no,
            "depth": 0,
            "doc": "",
        })
    return items


def extract_outline(path, cfg):
    norm_p, src = read_text_file(path, cfg)
    ext = os.path.splitext(norm_p)[1].lower()
    if ext == ".py":
        items = parse_python_outline(src)
    elif ext in BRACE_PATTERNS:
        items = parse_brace_outline(src, ext)
    elif ext == ".md":
        items = parse_markdown_outline(src)
    elif ext == ".json":
        items = parse_json_outline(src)
    else:
        items = []
    return norm_p, src, items


def format_outline(norm_p, total_lines, items, max_symbols):
    shown = items[:max_symbols]
    header = f"File: {norm_p} ({total_lines} lines, {len(items)} symbols)"
    if not shown:
        return header + "\n(no structural symbols detected)"
    lines = [header]
    for it in shown:
        indent = "  " * it["depth"]
        doc = f"  # {it['doc']}" if it["doc"] else ""
        lines.append(f"{indent}L{it['start']}-L{it['end']} [{it['kind']}] {it['signature']}{doc}")
    if len(items) > max_symbols:
        lines.append(f"... ({len(items) - max_symbols} more symbols truncated)")
    return "\n".join(lines)


# ---------- Tool implementations ----------

def tool_get_outline(args, cfg):
    path = args.get("path", "")
    max_sym = int(args.get("max_symbols") or cfg.get("default_max_symbols", 120))
    norm_p, src, items = extract_outline(path, cfg)
    return format_outline(norm_p, len(src.splitlines()), items, max_sym)


def tool_read_symbol(args, cfg):
    path = args.get("path", "")
    symbol = (args.get("symbol") or "").strip()
    if not symbol:
        raise ValueError("symbol must be non-empty")
    max_lines = int(args.get("max_lines") or cfg.get("default_max_lines", 200))
    norm_p, src, items = extract_outline(path, cfg)
    matches = [it for it in items if it["qualname"] == symbol]
    if not matches:
        matches = [it for it in items if it["name"] == symbol]
    if not matches:
        low = symbol.lower()
        matches = [it for it in items if low in it["qualname"].lower()]
    if not matches:
        avail = ", ".join(it["qualname"] for it in items[:20])
        raise ValueError(f"Symbol '{symbol}' not found in {norm_p}. Available: {avail}")

    target = matches[0]
    src_lines = src.splitlines()
    start = max(1, target["start"])
    end = min(len(src_lines), target["end"])
    clipped = False
    if end - start + 1 > max_lines:
        end = start + max_lines - 1
        clipped = True
    out = [f"Symbol: {target['qualname']} ({norm_p}:L{start}-L{end})"]
    for ln in range(start, end + 1):
        out.append(f"{ln:4d}: {src_lines[ln - 1]}")
    if clipped:
        out.append(f"... (truncated at {max_lines} lines; original ends at L{target['end']})")
    return "\n".join(out)


def tool_search_symbols(args, cfg):
    directory = os.path.abspath(os.path.expanduser(args.get("directory") or "."))
    query = (args.get("query") or "").strip().lower()
    if not query:
        raise ValueError("query must be non-empty")
    if not os.path.isdir(directory):
        raise FileNotFoundError(f"Directory not found: {directory}")
    max_res = int(args.get("max_results") or cfg.get("default_max_results", 40))
    skip_dirs = set(cfg.get("skip_dirs", []))
    supported_exts = {".py", ".md", ".json"} | set(BRACE_PATTERNS.keys())

    hits = []
    for root, dirs, files in os.walk(directory):
        dirs[:] = sorted(d for d in dirs if d not in skip_dirs and not d.startswith("."))
        for fn in sorted(files):
            ext = os.path.splitext(fn)[1].lower()
            if ext not in supported_exts:
                continue
            fp = os.path.join(root, fn)
            try:
                _, _, items = extract_outline(fp, cfg)
            except Exception:
                continue
            rel = os.path.relpath(fp, directory).replace("\\", "/")
            for it in items:
                if query in it["qualname"].lower() or query in it["signature"].lower():
                    hits.append(f"{rel}:L{it['start']}-L{it['end']} [{it['kind']}] {it['signature']}")
                    if len(hits) >= max_res:
                        return "\n".join(hits) + f"\n... (capped at {max_res} results)"
    return "\n".join(hits) if hits else f"No symbols matching '{query}' in {directory}"


TOOL_SCHEMAS = [
    {
        "name": "get_outline",
        "description": "Extract symbol outline (classes, functions, methods, headings) with line ranges from a source file without loading its full body.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to the file"},
                "max_symbols": {"type": "integer", "description": "Maximum symbols to return"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "read_symbol",
        "description": "Read only the source lines of a specific symbol (e.g. 'ClassName.method' or 'func_name') from a file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to the file"},
                "symbol": {"type": "string", "description": "Symbol name or Class.method"},
                "max_lines": {"type": "integer", "description": "Maximum lines to return"},
            },
            "required": ["path", "symbol"],
        },
    },
    {
        "name": "search_symbols",
        "description": "Search symbol definitions (classes, functions, types, headings) across a directory by name.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "directory": {"type": "string", "description": "Root directory to scan"},
                "query": {"type": "string", "description": "Case-insensitive substring to match"},
                "max_results": {"type": "integer", "description": "Maximum matching symbols"},
            },
            "required": ["directory", "query"],
        },
    },
]

TOOL_HANDLERS = {
    "get_outline": tool_get_outline,
    "read_symbol": tool_read_symbol,
    "search_symbols": tool_search_symbols,
}


# ---------- MCP JSON-RPC 2.0 stdio server ----------

def handle_rpc(req, cfg):
    if not isinstance(req, dict):
        return None
    method = req.get("method")
    req_id = req.get("id")
    params = req.get("params") or {}

    # Notifications have no id -> never reply
    if req_id is None:
        return None

    if method == "initialize":
        proto = params.get("protocolVersion") or "2024-11-05"
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": proto,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "code-outline", "version": "0.1.0"},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOL_SCHEMAS}}
    if method == "tools/call":
        name = params.get("name", "")
        args = params.get("arguments") or {}
        fn = TOOL_HANDLERS.get(name)
        if not fn:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": f"Unknown tool: {name}"}], "isError": True},
            }
        try:
            text = fn(args, cfg)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": text}], "isError": False},
            }
        except Exception as e:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": str(e)}], "isError": True},
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio(cfg):
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception as e:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(e)}}
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
            continue
        resp = handle_rpc(req, cfg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


def run_cli(argv, cfg):
    p = argparse.ArgumentParser(prog="code_outline_mcp.py")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_out = sub.add_parser("outline")
    p_out.add_argument("path")
    p_out.add_argument("--max-symbols", type=int, default=120)

    p_read = sub.add_parser("read")
    p_read.add_argument("path")
    p_read.add_argument("symbol")
    p_read.add_argument("--max-lines", type=int, default=200)

    p_srch = sub.add_parser("search")
    p_srch.add_argument("directory")
    p_srch.add_argument("query")
    p_srch.add_argument("--max-results", type=int, default=40)

    a = p.parse_args(argv)
    if a.cmd == "outline":
        print(tool_get_outline({"path": a.path, "max_symbols": a.max_symbols}, cfg))
    elif a.cmd == "read":
        print(tool_read_symbol({"path": a.path, "symbol": a.symbol, "max_lines": a.max_lines}, cfg))
    elif a.cmd == "search":
        print(tool_search_symbols({"directory": a.directory, "query": a.query, "max_results": a.max_results}, cfg))


def main():
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cfg = load_config()
    if len(sys.argv) > 1:
        run_cli(sys.argv[1:], cfg)
    else:
        serve_stdio(cfg)


if __name__ == "__main__":
    main()
