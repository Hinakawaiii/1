---
name: quota-guard
description: Configure or inspect the quota-guard plugin (switch off/balanced/strict, change subagent/image budgets, read the saved-calls report, explain a blocked call). Use when the user asks about quota usage, wasted calls, or a call blocked by quota-guard.
---

# Quota Guard 配置与报告

配置文件：`$PLUGIN_ROOT/config.json`，每次钩子调用都会重新读取，改完即生效。环境变量 `QUOTA_GUARD_MODE` 可临时覆盖 `mode`。

## 模式
- `off`：全部关闭。
- `balanced`（默认）：去重、失败重试保护、轮询保护、预算询问；第 40 次模型调用起提醒收口。
- `strict`：同上，提醒提前到 25 次，并在 80 次时终止当前回合。

## 调整预算
修改 `budgets`（如 `"invoke_subagent": 10`）。超出预算时不会直接拒绝，而是向用户 `ask` 确认。设为很大的数即等于关闭。

## 报告
`$PLUGIN_DATA/metrics.jsonl`（缺省 `<plugin>/.data/`）每回合一行：
`{"ts","conversationId","invocations","blocked_dup","blocked_retry","blocked_poll","asked_budget"}`。
被拦截的每一次调用约等于省下一轮模型调用加其上下文：
`jq -s 'map(.blocked_dup+.blocked_retry+.blocked_poll)|add' metrics.jsonl`

## 解释拦截
- "重复读取"：同一参数的只读调用在没有任何修改后重复出现超过 `max_repeats` 次。复用先前结果；若上下文确已丢失，先做一次会改变状态的操作或换用不同参数（例如不同行区间）。
- "重试失败"：同一命令已失败 `max_failures` 次且之间没有编辑或环境变更。先修复原因。
- "轮询"：对后台任务状态的重复查询。等待系统通知。
