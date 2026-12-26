# SQLite & JSONL Lens 插件设计文档

> 目标：用只读、有界上限的方式探查本地 SQLite 库与 JSONL 数据流，替代手写临时脚本。

## 1. 只读安全双保险

1. **引擎级只读**：通过 URI `mode=ro` 打开数据库，并强制执行 `PRAGMA query_only = ON;`。
2. **语句级白名单**：拒绝多语句分号、拒绝 `INSERT`/`UPDATE`/`DELETE`/`DROP`/`ALTER`/`ATTACH` 等关键字，仅放行 `SELECT`、`WITH`、`EXPLAIN` 与只读 `PRAGMA`。
3. **输出有界**：默认 `limit=50`（上限 200），单格文本超 200 字符截断，BLOB 仅展示字节长度。

## 2. 架构

```text
sqlite-lens/
├── plugin.json
├── mcp_config.json             Stdio MCP 服务（inspect_schema / query_readonly / summarize_jsonl）
├── config.json                 默认行数、单元格截断上限
├── rules/AGENTS.md             只读探查规则（2 条）
├── skills/sqlite-lens/         MCP 与 CLI 指南
├── scripts/sqlite_lens_mcp.py  纯标准库服务与 CLI
└── tests/                      单测
```

## 3. 测试

```bash
python3 -B sqlite-lens/tests/test_sqlite_lens.py
```
