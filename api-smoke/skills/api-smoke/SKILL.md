---
name: api-smoke
description: Wait for local service /health readiness and run declarative JSON HTTP contract smoke suites (status, JSON key/value assertions, P50/P95 latency). Use when verifying local API servers or endpoints.
---

# API Smoke 本地接口探测与契约回归

脚本：`$PLUGIN_ROOT/scripts/api_smoke.py`（纯标准库，**无 Hook 延迟**，默认只允许 `localhost`/`127.0.0.1`/`::1`）。

## 1. 等待服务就绪 (`wait`)
```bash
python3 -B "$PLUGIN_ROOT/scripts/api_smoke.py" wait --url http://127.0.0.1:8000/health --expect-json status=ok --timeout 30
```

## 2. 执行契约回归 (`run`)
```bash
python3 -B "$PLUGIN_ROOT/scripts/api_smoke.py" run --suite tests/smoke_suite.json --base-url http://127.0.0.1:8000
```

用例 JSON 数组示例：
```json
[
  {
    "name": "health",
    "method": "GET",
    "path": "/health",
    "expect_status": 200,
    "expect_keys": ["status"],
    "expect_equals": {"status": "ok"},
    "max_ms": 200
  }
]
```
