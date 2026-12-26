---
name: session-memory
description: Manage cross-session handoff recovery and concise workspace notes (remember commands/pitfalls, list or forget notes, inspect or clear bridged handoff.md). Use when starting from a previous handoff or saving durable project knowledge across conversations.
---

# Session Memory 管理与跨会话交接

脚本：`$PLUGIN_ROOT/scripts/session_memory.py`；数据目录：`$PLUGIN_DATA`（缺省 `<plugin>/.data/`）。
本插件仅挂载 `SessionStart` 与 `Stop`，回合内零运行开销。

## 与 `context-diet` 的衔接
1. `context-diet` 在旧会话生成 `<artifactDirectoryPath>/scratch/handoff.md`。
2. `Stop` 时 `session-memory` 会自动将其镜像到 `$PLUGIN_DATA/handoffs/<workspace_key>.json`。
3. 在同一工作区打开新会话时，`SessionStart` 自动注入交接预览与持久化文件路径。

## 常用命令
```bash
# 查看当前工作区记忆与交接摘要
python3 "$PLUGIN_ROOT/scripts/session_memory.py" list --workspace "$(pwd)"

# 记录一条高复用项目备忘（category: cmd | pitfall | convention | note）
python3 "$PLUGIN_ROOT/scripts/session_memory.py" remember --workspace "$(pwd)" --category cmd --text "跑单测: python3 -B -m unittest"

# 读取完整交接正文
python3 "$PLUGIN_ROOT/scripts/session_memory.py" show-handoff --workspace "$(pwd)"

# 删除指定条目的备忘或清理交接
python3 "$PLUGIN_ROOT/scripts/session_memory.py" forget --workspace "$(pwd)" --index 1
python3 "$PLUGIN_ROOT/scripts/session_memory.py" forget --workspace "$(pwd)" --clear-handoff
```
