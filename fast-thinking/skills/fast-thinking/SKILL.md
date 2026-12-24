---
name: fast-thinking
description: Configure or inspect the fast-thinking plugin (switch off/balanced/aggressive mode, read latency metrics, diagnose why a turn was slow). Use when the user asks about thinking speed, latency, or fast mode.
---

# Fast Thinking 配置与诊断

插件目录由 `$PLUGIN_ROOT` 指向，配置文件为 `config.json`。

## 切换模式
编辑 `config.json` 的 `mode` 字段：`off` | `balanced`（默认）| `aggressive`。
修改后无需重启，下一次模型调用即生效（脚本每次读取配置）。

## 查看指标
指标写入 `$PLUGIN_DATA/metrics.jsonl`（未设置则为 `<plugin>/.data/metrics.jsonl`），每行一个回合：
`{"ts", "conversationId", "invocations", "nudges", "complexity"}`。
可用 `jq -s 'map(.invocations)|add/length' metrics.jsonl` 计算平均每回合模型调用次数。

## 诊断慢回合
1. 看该回合 `invocations` 是否很高（>10 通常是串行工具调用或反复探索）。
2. 检查是否存在可并行却被串行执行的读/搜索调用。
3. 若任务确属复杂，把它视为正常，不要强行压缩思考。
