# Smart Test Runner 插件设计文档

> 目标：在多测试文件仓库中快速路由受影响的最小测试集，并输出浓缩的失败摘要，避免全量慢跑和长 traceback 刷屏。

## 1. 机制与边界

- **静态依赖图**：用标准库 `ast` 解析所有 `.py` 文件的绝对与相对 `import`，构建反向依赖图并 BFS 追踪至测试文件，再辅以文件名词干回退匹配。动态反射加载或隐式字符串导入无法静态感知，应在最终合并前跑全量测试兜底。
- **不污染工作区**：运行子进程时强制设置 `PYTHONDONTWRITEBYTECODE=1` 与 `-B`，使用 `pytest` 时把缓存目录指向 `/tmp/str_pytest_cache`。
- **零 Hook 延迟**：仅注册 `mcp_config.json` 与 Skill，不挂载生命周期 Hook。

## 2. 架构

```text
smart-test-runner/
├── plugin.json
├── mcp_config.json               Stdio MCP 服务（affected_tests / run_compact_tests）
├── config.json                   测试目录、跳过目录、超时与截断行数
├── rules/AGENTS.md               增量路由规则（2 条）
├── skills/smart-test-runner/     MCP 与 CLI 说明
├── scripts/smart_test_runner.py  纯标准库 AST 路由 + 紧凑执行器
└── tests/                        单测
```

## 3. 测试

```bash
python3 -B smart-test-runner/tests/test_smart_test_runner.py
```
