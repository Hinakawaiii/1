---
name: safety-guard
description: Configure or inspect the safety-guard plugin (switch off/balanced/strict mode, read security block metrics, or explain why a dangerous command, sensitive file, or secret was blocked). Use when the user asks about safety checks, secret protection, or a call blocked by safety-guard.
---

# Safety Guard 配置与报告

配置：`$PLUGIN_ROOT/config.json`，每次工具调用自动读取；环境变量 `SAFETY_GUARD_MODE` 可临时覆盖 `mode`。

## 模式
- `off`：关闭全部检查。
- `balanced`（默认）：拦截极高危命令与明文密钥写入；不可逆命令与敏感文件修改触发 `force_ask`；读取敏感文件触发 `ask`。
- `strict`：读取敏感文件也直接 `deny`。

## 报告
`$PLUGIN_DATA/metrics.jsonl`（缺省 `<plugin>/.data/`）每回合一行：
`{"ts","conversationId","denied_cmd","asked_cmd","sensitive_file","denied_secret"}`。

## 常见拦截处理
- **明文密钥拦截**：移除代码或命令行中的硬编码 Key，改用环境变量或凭证提示。
- **敏感文件访问**：优先查阅 `.env.example` / 配置模板；确需操作时等待用户确认。
- **高危命令确认**：核对路径与命令参数后交由用户确认执行。
