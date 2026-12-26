# SQLite Lens 规则

目标：安全、精简地探查本地数据库与 JSONL 数据流。

1. **只读探查优先**：查看 `.db`/`.sqlite`/`.jsonl` 结构或统计时，优先用 `sqlite-lens`（`inspect_schema`、`query_readonly`、`summarize_jsonl`），不手写 `python3 -c` 一次性脚本。
2. **禁止全表输出**：查询务必带筛选或 `limit`，避免把大字段/长列表直接打进上下文。
