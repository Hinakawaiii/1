# Verify Gate 插件设计文档

> 目标：在交付给用户前兜住"改完代码忘记验证"和"明显语法破坏"，同时避免干扰正常文档编辑或陷入死循环。

## 1. 先说清边界

- `PostToolUse` 在 Antigravity 中只能通过 `overwriteResult` 替换原工具返回值（无法追加文本），因此本插件**不用 `overwriteResult` 破坏编辑器输出**，而是把秒级静态检查出的语法错误记入状态，在下一轮 `PreInvocation` 以 `systemMessage` 注入修复提示。
- Python 语法检查使用内存级 `compile(src, path, "exec")`，**不会在目标仓库生成 `__pycache__`**。
- 对于不具备内置零依赖解析器的语言（JS/TS/Go/Rust 等），通过追踪"代码修改未验证"状态，在 `Stop` 前敦促运行项目自有工具（`tsc`、`pytest`、`go test` 等）。

## 2. 工作流

```mermaid
flowchart TD
  E[PostToolUse 编辑工具] --> C{代码后缀且非 scratch?}
  C -->|是| D[记录 dirty + 内存语法预检]
  D -->|语法错| L[存 lint_errors -> 下轮 PreInvocation 提醒]
  T[PostToolUse run_command] --> V{命中测试/校验命令且成功?}
  V -->|是| CL[清空 dirty 与 lint_errors, verified=true]
  S[Stop] --> G{NO_TOOL_CALL 且 !continuationActive 且未提醒过?}
  G -->|有 dirty 或 lint_errors| CONT["decision: continue（每回合最多 1 次）"]
  G -->|否则| OK["{} 落盘 metrics.jsonl"]
```

## 3. 防死循环与不误伤保证

1. **最多拦截一次**：状态中的 `stop_nudged` 与宿主传入的 `continuationActive` 双重保护，同一回合绝不重复拦截 `Stop`。
2. **仅拦截正常收尾**：当 `terminationReason` 为 `USER_CANCELED`、`ERROR`、`MAX_INVOCATIONS` 等非 `NO_TOOL_CALL` 状态时直接放行。
3. **忽略文档与临时目录**：`.md`、`.txt` 等非代码文件及 `/scratch/`、`/.data/`、`/.gemini/` 下文件不计入待验证门禁。
4. **零编辑零磁盘写入**：纯问答回合若无状态文件，`PreInvocation` 快速返回 `{}` 不写盘。

## 4. 架构

```text
verify-gate/
├── plugin.json
├── hooks.json             PreInvocation / PostToolUse(编辑+命令) / Stop
├── config.json            代码后缀、语法检查后缀、验证命令正则
├── rules/AGENTS.md        常驻验证规范（3 条）
├── skills/verify-gate/    配置与报告说明
├── scripts/verify_gate.py 单入口（仅标准库，fail-open）
└── tests/                 单测
```

## 5. 测试

```bash
python3 -B verify-gate/tests/test_verify_gate.py
```
