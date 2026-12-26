---
name: log-slicer
description: Digest large build logs, test logs, and repeated tracebacks via MCP (group_tracebacks, tail_errors, log_window) or CLI without flooding the context window. Use when diagnosing verbose error logs.
---

# Log Slicer MCP 使用指南

本插件通过 `mcp_config.json` 提供纯标准库 Stdio MCP 工具（无 Hook 开销）。

## 暴露工具
1. `group_tracebacks(path, max_groups=8, fold_noise=True)`：按异常签名聚类合并重复的 Python/Node/Go Traceback，折叠 `site-packages`/`node_modules` 噪音帧，保留业务代码帧与出现次数。
2. `tail_errors(path, max_blocks=10, context_lines=3)`：从后往前提取去重后的报错片段与少量上下文行。
3. `log_window(path, pattern, before=5, after=15, max_hits=5)`：按正则定位日志命中的有限窗口。

## CLI 调试
```bash
python3 -B "$PLUGIN_ROOT/scripts/log_slicer_mcp.py" tracebacks app.log
python3 -B "$PLUGIN_ROOT/scripts/log_slicer_mcp.py" errors app.log
python3 -B "$PLUGIN_ROOT/scripts/log_slicer_mcp.py" window app.log "TimeoutError"
```
