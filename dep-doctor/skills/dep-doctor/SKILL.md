---
name: dep-doctor
description: Audit Python imports against requirements*.txt/pyproject.toml, detect unguarded Windows/POSIX platform modules, and inspect installed dependencies in the current environment. Use when debugging missing imports or cross-platform setup issues.
---

# Dep Doctor 使用指南

脚本：`$PLUGIN_ROOT/scripts/dep_doctor.py`（纯标准库，**无 Hook 延迟**）。

## 常用命令
```bash
# 1. 静态检查 AST 导入 vs requirements / 跨平台保护
python3 -B "$PLUGIN_ROOT/scripts/dep_doctor.py" check --root /path/to/repo

# 2. 检查当前环境已安装/缺失依赖与 CRLF/LF 行尾异常
python3 -B "$PLUGIN_ROOT/scripts/dep_doctor.py" env --root /path/to/repo
```
