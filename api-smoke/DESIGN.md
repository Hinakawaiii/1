# API Smoke 插件设计文档

> 目标：为本地引擎与 HTTP 服务提供可复用的就绪等待、契约断言和延迟统计，替代一次性 `curl` 与轮询脚本。

## 1. 安全与边界

- **默认仅限回环地址**：未显式传入 `--allow-remote` 时，拒绝请求非 `localhost` / `127.0.0.1` / `::1` 目标，避免误打远程或生产环境。
- **环境变量注入**：请求头和 JSON 请求体支持 `${ENV_VAR}` 占位符，防止测试套件中硬编码令牌。
- **零 Hook 延迟**：不注册任何生命周期 Hook，仅按需调用。

## 2. 架构

```text
api-smoke/
├── plugin.json
├── config.json         回环白名单、默认超时与输出截断上限
├── rules/AGENTS.md     本地接口验证规则（2 条）
├── skills/api-smoke/   wait 与 run 用法说明
├── scripts/api_smoke.py 纯标准库 HTTP 探测与契约执行器
└── tests/              使用本地 Mock HTTPServer 的单测
```

## 3. 测试

```bash
python3 -B api-smoke/tests/test_api_smoke.py
```
