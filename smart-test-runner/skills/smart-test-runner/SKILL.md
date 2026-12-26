---
name: smart-test-runner
description: Find affected test files from modified Python source files using AST import graphs and run targeted tests with compact failure output. Use when running incremental tests in multi-module repositories.
---

# Smart Test Runner 使用指南

本插件通过 `mcp_config.json` 提供本地零依赖 Stdio MCP 服务（无 Hook 运行开销）。

## 暴露工具
1. `affected_tests(root, changed_files)`：基于标准库 `ast` 构建项目内部 `import` 反向依赖图，结合文件名映射返回直接与传递受影响的测试列表。
2. `run_compact_tests(root, targets, runner="auto", max_fail_lines=20)`：运行指定测试子集（`PYTHONDONTWRITEBYTECODE=1` 避免产生 `__pycache__`），只输出汇总与折叠后的失败核心行。

## 独立 CLI 用法
```bash
python3 -B "$PLUGIN_ROOT/scripts/smart_test_runner.py" affected --root /path/to/repo --files src/mod.py
python3 -B "$PLUGIN_ROOT/scripts/smart_test_runner.py" run --root /path/to/repo --targets tests/test_mod.py
```
