---
name: git-hygiene
description: Configure or inspect git-hygiene (commit checklist, artifact staging protection, --no-verify guard, and protected branch commit guard). Use when preparing commits, PRs, or debugging a git command blocked by git-hygiene.
---

# Git Hygiene 提交卫生指南

配置：`$PLUGIN_ROOT/config.json`，每次 `run_command` 调用实时读取；环境变量 `GIT_HYGIENE_MODE` 可覆盖 `mode`。

## 模式对比
- `off`：关闭检查。
- `balanced`（默认）：拦截显式暂存 `.data`/`__pycache__` 等缓存产物；当工作区存在未忽略的脏目录时对 `git add .`/`-A` 提示确认；对 `--no-verify` 触发 `ask`。
- `strict`：禁止 `--no-verify`（`deny`），并对直接在 `main`/`master` 分支 `git commit` 触发 `ask`。

## 提交前建议清单
1. `git status` 确认无临时文件与运行数据（`.data/`、`__pycache__/`）。
2. `git diff --cached --stat` 核对改动文件列表与范围是否一致。
3. Commit message 首行说明“改了什么 + 为什么”。
