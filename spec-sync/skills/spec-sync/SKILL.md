---
name: spec-sync
description: Check Markdown files for broken local links, compare documented Python CLI flags against real argparse definitions, and summarize plan/spec checklist completion. Use when auditing documentation accuracy or milestone progress.
---

# Spec Sync 文档与计划对齐指南

脚本：`$PLUGIN_ROOT/scripts/spec_sync.py`（纯标准库，**无 Hook 延迟**）。

## 常用命令
```bash
# 1. 检查全库 Markdown 相对路径链接
python3 -B "$PLUGIN_ROOT/scripts/spec_sync.py" links --root /path/to/repo

# 2. 检查文档中的 Python 脚本 --flag 是否与 argparse 源码一致
python3 -B "$PLUGIN_ROOT/scripts/spec_sync.py" cli-drift --root /path/to/repo

# 3. 汇总 docs/plans / docs/specs / README 的任务勾选进度
python3 -B "$PLUGIN_ROOT/scripts/spec_sync.py" plans --root /path/to/repo
```
