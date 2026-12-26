---
name: sqlite-lens
description: Inspect local SQLite database schemas, run strictly read-only bounded queries, and summarize large JSONL files via MCP or CLI. Use when exploring .db, .sqlite, or .jsonl files.
---

# SQLite & JSONL Lens 使用指南

本插件通过 `mcp_config.json` 提供纯标准库只读 Stdio MCP 工具（无 Hook 延迟）。

## 暴露工具
1. `inspect_schema(path)`：列出所有表、行数、列类型与索引信息。
2. `query_readonly(path, sql, limit=50)`：使用 SQLite `mode=ro` + `PRAGMA query_only=ON` 执行单条 `SELECT`/`WITH`/`EXPLAIN` 查询并截断长单元格。
3. `summarize_jsonl(path, max_lines=5000, sample_rows=3)`：统计 JSONL 行数、字段分布与样例行。

## CLI 调试
```bash
python3 -B "$PLUGIN_ROOT/scripts/sqlite_lens_mcp.py" schema app.db
python3 -B "$PLUGIN_ROOT/scripts/sqlite_lens_mcp.py" query app.db "SELECT * FROM items"
python3 -B "$PLUGIN_ROOT/scripts/sqlite_lens_mcp.py" jsonl metrics.jsonl
```
