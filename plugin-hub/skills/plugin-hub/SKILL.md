---
name: plugin-hub
description: Inspect plugin suite health (doctor & hook latency benchmark), aggregate metrics.jsonl reports (Markdown/HTML), preview or switch presets across plugins, and copy-install plugin folders safely. Use when managing multiple Antigravity plugins together.
---

# Plugin Hub 套件管家

脚本：`$PLUGIN_ROOT/scripts/plugin_hub.py`（纯标准库，**不注册任何 Hook**，零运行开销）。

## 1. 体检与延迟压测 (`doctor`)
检查全部插件清单、`hooks.json` 结构、`rules/AGENTS.md` 体积预算（24KB/文件、20,000 tokens 全局预算）及 Hook 进程冷启动叠加耗时：
```bash
python3 -B "$PLUGIN_ROOT/scripts/plugin_hub.py" doctor --root /path/to/plugins-repo
python3 -B "$PLUGIN_ROOT/scripts/plugin_hub.py" doctor --root /path/to/plugins-repo --bench
```

## 2. 跨插件指标聚合 (`report`)
聚合各插件 `$PLUGIN_DATA` / `.data/metrics.jsonl`：
```bash
python3 -B "$PLUGIN_ROOT/scripts/plugin_hub.py" report --root /path/to/plugins-repo
python3 -B "$PLUGIN_ROOT/scripts/plugin_hub.py" report --root /path/to/plugins-repo --html /tmp/plugin-report.html
```

## 3. 套件模式联动 (`profile`)
默认 dry-run 仅预览差异，传入 `--apply` 才会写入各插件 `config.json`：
```bash
python3 -B "$PLUGIN_ROOT/scripts/plugin_hub.py" profile eco --root /path/to/plugins-repo
python3 -B "$PLUGIN_ROOT/scripts/plugin_hub.py" profile balanced --root /path/to/plugins-repo --apply
```

## 4. 安全复制安装 (`sync`)
将选定插件目录复制到目标插件目录（默认跳过根目录主题、不触碰其他已有插件与 `config.json` 主题配置；更新同名插件时默认保留目标内已有 `config.json`，传入 `--skip-existing` 可完全跳过已安装的插件）：
```bash
python3 -B "$PLUGIN_ROOT/scripts/plugin_hub.py" sync --source /path/to/plugins-repo --target ~/.gemini/config/plugins
python3 -B "$PLUGIN_ROOT/scripts/plugin_hub.py" sync --source /path/to/plugins-repo --target ~/.gemini/config/plugins --skip-existing --apply
```
