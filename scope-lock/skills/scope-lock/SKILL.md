---
name: scope-lock
description: Configure or inspect the scope-lock plugin (read_only_paths, allowed_write_paths, no_delete/no_move locks, and anti-drift constraint anchor). Use when restricting edits to specific directories or enforcing no-delete/no-move constraints.
---

# Scope Lock 配置与范围锁

配置：`$PLUGIN_ROOT/config.json`，每次触发实时读取；环境变量 `SCOPE_LOCK_MODE` 可覆盖 `mode`（`off` / `balanced` / `strict`）。

## 保护模式
1. **静态路径锁**：在 `config.json` 配置 `read_only_paths`（后缀/子串/目录前缀匹配）或 `allowed_write_paths`（非空时仅允许修改白名单内路径）。
2. **会话自动禁删/禁移锁**：当用户首轮提示明确提出“不删除/不要删除/不移动/不要移动”等约束时，自动在本会话锁定删除与移动命令，并在长回合中发一次约束锚点提醒。
3. **处理拦截**：`balanced` 模式以 `ask` 向用户二次确认，`strict` 模式直接 `deny`。
