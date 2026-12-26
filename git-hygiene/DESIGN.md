# Git Hygiene 插件设计文档

> 目标：在执行 `git` 操作时提前拦住脏缓存入库与 `--no-verify` 绕过行为，不增加非 Git 命令的运行开销。

## 1. 与已有插件的分工

- `safety-guard` 管**破坏性/不可逆操作与密钥泄露**（`git push --force`、`git reset --hard`、`git clean -fd`）。
- `scope-lock` 管**用户指定的禁删/禁移与范围锁**（`git rm`、`git mv`）。
- **git-hygiene** 管**提交质量与仓库整洁**（`--no-verify`、暂存 `.data`/`__pycache__`、宽泛 `git add` 提示、受保护分支提交确认）。

## 2. 零子进程快速判断

- 非 `git` 命令立即返回 `{}`，不加锁也不读盘。
- 检查当前分支和 `.gitignore` 时直接读取 `.git/HEAD` 与 `.gitignore` 文件，不嵌套启动 `git` 子进程；并支持解析 `git -C <dir>` 参数。

## 3. 架构

```text
git-hygiene/
├── plugin.json
├── hooks.json             PreToolUse(run_command) / Stop
├── config.json            保护分支、脏目录/后缀列表、模式配置
├── rules/AGENTS.md        提交卫生规则（3 条）
├── skills/git-hygiene/    模式说明与提交清单
├── scripts/git_hygiene.py 单入口（仅标准库，fail-open）
└── tests/                 单测
```

## 4. 测试

```bash
python3 -B git-hygiene/tests/test_git_hygiene.py
```
