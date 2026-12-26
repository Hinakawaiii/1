# Code Outline MCP 插件设计文档

> 目标：填补仓库 `mcp_config.json` 能力空白，用符号级骨架定位替代大文件盲目整读，从源头配合 `context-diet` 与 `quota-guard` 减少上下文与往返。

## 1. 与 `context-diet` 的关系

- `context-diet` 在工具层按字节/行数截断 `view_file`（防止误吞整文件），但模型在未知文件中仍需要先找函数在哪几行。
- `code-outline` 提供 `get_outline` / `read_symbol` / `search_symbols` 三个纯只读 MCP 工具，先拿签名与行号，再精确读取目标函数片段。

## 2. 技术选型与边界

- **零外部依赖**：标准库实现 JSON-RPC 2.0 Stdio MCP 协议（`initialize` / `tools/list` / `tools/call`），Python 使用 `ast` 精确提取类、方法、异步函数、装饰器起止行及首行 docstring；JS/TS、Go、Rust、Java、C/C++、Markdown、JSON 使用轻量解析。
- **零 Hook 延迟**：不使用 `hooks.json`，不会增加每次工具调用或推理的进程启动开销。
- **已知限制**：
  - 非 Python 语言为正则 + 大括号匹配，极特殊语法（如宏生成函数或字符串内未转义花括号）下起止行号仅作近似定位。
  - `mcp_config.json` 默认使用 `python3`；Windows 环境若无 `python3`，可将 `command` 改为 `python`。

## 3. 架构

```text
code-outline/
├── plugin.json
├── mcp_config.json            Stdio MCP 服务定义
├── config.json                文件体积上限、忽略目录、默认返回上限
├── rules/AGENTS.md            先骨架后精读规则（3 条）
├── skills/code-outline/       MCP 工具与独立 CLI 指南
├── scripts/code_outline_mcp.py MCP 服务器 + CLI 入口（仅标准库）
└── tests/                     MCP 协议握手与解析单测
```

## 4. 测试

```bash
python3 -B code-outline/tests/test_code_outline.py
```
