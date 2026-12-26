---
name: code-outline
description: Use the code-outline MCP tools (get_outline, read_symbol, search_symbols) or fallback CLI to inspect symbol skeletons and read targeted functions/classes without loading huge files. Use when navigating large source files or searching symbol definitions.
---

# Code Outline MCP 使用指南

本插件通过 `mcp_config.json` 提供本地零依赖 Stdio MCP 服务（不挂载生命周期 Hook，回合内零额外开销）。

## 暴露工具
1. `get_outline(path, max_symbols=120)`：输出文件的符号列表（类型、签名、起止行号）。
   - Python 使用标准库 `ast` 精确解析；
   - JS/TS、Go、Rust、Java、C/C++、Markdown、JSON 使用轻量解析。
2. `read_symbol(path, symbol, max_lines=200)`：按 `Class.method` 或 `func_name` 直接返回该符号对应行区间源码（带行号）。
3. `search_symbols(directory, query, max_results=40)`：按名称关键字跨目录搜索符号定义。

## 独立 CLI 调试（不走 MCP 时）
```bash
python3 -B "$PLUGIN_ROOT/scripts/code_outline_mcp.py" outline path/to/file.py
python3 -B "$PLUGIN_ROOT/scripts/code_outline_mcp.py" read path/to/file.py Class.method
python3 -B "$PLUGIN_ROOT/scripts/code_outline_mcp.py" search ./src query_name
```
