# Safety Guard 插件设计文档

> 目标：在不阻断日常正常开发的前提下，拦截不可逆高危操作与明文凭据泄露。

## 1. 边界与职责分工

- 仅负责**通用安全底线**（高危系统/Git 命令、敏感凭证文件、明文密钥特征扫描），不与 `quota-guard`（重复/轮询/预算）、`context-diet`（体量控制）或 `scope-lock`（任务级路径白名单）重叠。
- 钩子仅能读取工具入参（拿不到文件实际内容或工具返回值），因此读取控制基于路径/文件名匹配，写入控制基于编辑工具参数内容匹配。
- **失败放行**：内部异常或损坏输入一律返回 `{}` 并退出 0；正常放行返回 `{}`，绝不输出 `decision: allow` 绕过宿主权限弹窗。

## 2. 检测维度与处置策略

| 风险类型 | 触发条件 | 动作 |
|---|---|---|
| 极高危命令 | `rm -rf /` 或 `~`、`mkfs`/`dd of=/dev/*`、`curl\|sh`、访问 `/opt/antigravity/tokens` | `deny` |
| 不可逆高风险命令 | `git push -f`、`git reset --hard`、`git clean -fd`、`rm -rf`、`DROP TABLE` 等 | `force_ask`（绕过缓存弹窗） |
| 写入明文密钥 | `write_to_file` / `replace_file_content` / `multi_replace_file_content` / `CommandLine` 含高置信密钥前缀或私钥块（自动跳过 `EXAMPLE`/`PLACEHOLDER` 等占位符） | `deny` |
| 敏感文件编辑 | `.env`（排除 `.env.example` 等模板）、`*.pem`、`*.key`、`id_rsa`、`~/.ssh/*` 等 | `force_ask` |
| 敏感文件读取 | 同上敏感文件 | `balanced`: `ask`；`strict`: `deny` |

## 3. 架构与延迟控制

```text
safety-guard/
├── plugin.json
├── hooks.json                SessionStart / PreToolUse(精准 matcher) / Stop
├── config.json               模式、命令正则、敏感路径与密钥模式（热读取）
├── rules/AGENTS.md           安全底线规则（4 条）
├── skills/safety-guard/      切换模式、查看拦截报告、处理建议
├── scripts/safety_guard.py   单入口（仅标准库，精准工具匹配快速退出）
└── tests/                    单测
```

- **精准 matcher**：`PreToolUse` 仅匹配 `run_command|view_file|write_to_file|replace_file_content|multi_replace_file_content`，**不挂 `PreInvocation`**，减少无谓触发。

## 4. 模式与环境变量

| 模式 | 极高危命令/密钥写入 | 不可逆命令/敏感编辑 | 敏感文件读取 |
|---|---|---|---|
| `off` | 关 | 关 | 关 |
| `balanced`（默认） | `deny` | `force_ask` | `ask` |
| `strict` | `deny` | `force_ask` | `deny` |

环境变量 `SAFETY_GUARD_MODE` 可临时覆盖配置中的 `mode`。

## 5. 测试

```bash
python3 -B safety-guard/tests/test_safety_guard.py
```
