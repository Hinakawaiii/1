---
name: context-diet
description: Configure or inspect the context-diet plugin (off/balanced/aggressive mode, read-clamp and command-rewrite settings, context size report) and write a handoff summary when context is large. Use when the user asks about context length, token bloat, or starting a fresh conversation without losing progress.
---

# Context Diet 配置、报告与交接

配置：`$PLUGIN_ROOT/config.json`，每次钩子调用重读，改完即生效；`CONTEXT_DIET_MODE` 环境变量可临时覆盖。

## 模式
- `off` 全关；`balanced` 默认（>30KB 的文件无范围时只返回前 250 行，显式范围上限 500 行，上下文约 300/600/900KB 分级提醒）；`aggressive` 阈值约减半。

## 报告
`$PLUGIN_DATA/metrics.jsonl`（缺省 `<plugin>/.data/`）每回合一行：
`{"ts","conversationId","ctx_kb","level","clamped_reads","rewritten_cmds"}`。
`ctx_kb` 是 transcript 文件大小，仅是上下文规模的粗略代理（约 4 字节 ≈ 1 token）。

## 写交接摘要
当被要求或收到上下文告警时，写入 `<artifactDirectoryPath>/scratch/handoff.md`，包含：
1. 目标与用户的关键约束；
2. 已完成（含已改动的文件路径）；
3. 关键决策与理由、已排除的方案；
4. 未完成项与下一步命令；
5. 需要新会话重新读取的最少文件清单。
控制在约 40 行以内，让用户可直接粘贴到新会话。

## 被改写的调用
- 看到"参数被 hook 改写"提示：文件只返回了部分行，按 `StartLine/EndLine` 继续读所需片段。
- 不想被改写：把 `read_bytes` 调大，或切换到 `off`。
