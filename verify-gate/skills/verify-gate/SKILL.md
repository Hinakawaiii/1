---
name: verify-gate
description: Configure or inspect the verify-gate plugin (switch off/balanced/strict mode, inspect verification coverage metrics, or understand why a syntax check or Stop verification gate triggered). Use when the user asks about test verification gates or post-edit checks.
---

# Verify Gate 配置与报告

配置：`$PLUGIN_ROOT/config.json`，每次触发实时读取；环境变量 `VERIFY_GATE_MODE` 可临时覆盖 `mode`。

## 模式
- `off`：关闭静态预检与停前门禁。
- `balanced`（默认）：编辑 `.py` / `.json` 后零副作用预检语法并在下轮 `PreInvocation` 提示；若本回合修改代码却未跑任何验证，在正常收尾前提醒一次。
- `strict`：同上（预留扩展更严格校验策略）。

## 报告
`$PLUGIN_DATA/metrics.jsonl`（缺省 `<plugin>/.data/`）每回合一行：
`{"ts","conversationId","edited_count","syntax_errors","verified","nudged_stop"}`。

## 触发停前提醒后怎么做
1. 运行与改动最相关的轻量检查或单测（可用 `python3 -B` 避免产生 `__pycache__`）。
2. 若当前环境确实无法运行测试，在最终回复中明确注明未验证范围即可（门禁每回合最多提醒一次，不会死循环）。
