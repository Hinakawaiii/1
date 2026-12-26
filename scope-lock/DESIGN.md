# Scope Lock 插件设计文档

> 目标：把用户对"修改范围"与"不删除/不移动已有文件"的口头要求变成可执行的 Hook 护栏，并在长回合中防止跑偏。

## 1. 与 `safety-guard` 的分工

| 插件 | 管什么 |
|---|---|
| `safety-guard` | 通用安全底线（密钥防泄露、高危 OS/Git 命令、`~/.ssh` 等敏感路径） |
| **scope-lock** | **任务与项目级范围边界**（只读路径、白名单路径、用户声明的禁删/禁移、目标锚点） |

## 2. 机制

1. **会话约束自动识别**：`PreInvocation`（`invocationNum==0`）扫描用户指令中的“不删除/不要删除/不移动/不要移动”等负向约束，开启本会话动态锁并提取前 120 字作约束锚点。
2. **文件/命令范围门禁**：`PreToolUse` 检查编辑工具的 `read_only_paths` / `allowed_write_paths`（自动放行当前会话的 `artifactDirectoryPath` 产物），并在禁删/禁移激活时拦截 `rm` / `mv` / `git rm` / `git mv`（`balanced` 下 `ask`，`strict` 下 `deny`）。
3. **无锁快速放行**：如果既未配置静态路径锁、本轮也未触发动态锁，不生成状态文件、不注入锚点，开销极低。

## 3. 架构

```text
scope-lock/
├── plugin.json
├── hooks.json             PreInvocation / PreToolUse(编辑+命令) / Stop
├── config.json            静态路径锁、负向约束关键词与锚点阈值
├── rules/AGENTS.md        范围遵守规则（3 条）
├── skills/scope-lock/     配置说明
├── scripts/scope_lock.py  单入口（仅标准库，fail-open）
└── tests/                 单测
```

## 4. 测试

```bash
python3 -B scope-lock/tests/test_scope_lock.py
```
