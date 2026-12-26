# Plugin Hub 插件设计文档

> 目标：在不增加任何 Hook 运行时延迟的前提下，为仓库内多插件套件提供"统一指标看板 + 规则/Hook 体检 + 模式联动 + 安全复制安装"。

## 1. 为什么不挂 Hook

`fast-thinking/DESIGN.md` 实测单次 Python Hook 冷启动约 145ms。若管理类插件也挂 `PreInvocation` 或 `PreToolUse`，会平白拖慢每轮对话。因此 `plugin-hub` **只包含 Skill + 规则 + CLI 工具**，零常驻开销。

## 2. 核心子命令

| 命令 | 作用 | 是否改写源仓库 |
|---|---|---|
| `doctor [--bench]` | 校验清单、`hooks.json`、`mcp_config.json`、统计全局 `rules` token 占比，并可选压测各插件 Hook 中位延迟 | 否（压测在临时目录运行） |
| `report [--json] [--html]` | 聚合全部插件的 `metrics.jsonl` 为统一终端摘要、JSON 或静态 HTML 看板 | 否 |
| `profile <preset> [--apply]` | 预览或一键联动切换各插件 `mode`（`off` / `balanced` / `eco` / `strict`） | 仅 `--apply` 时更新 `config.json` |
| `sync --target <dir> [--apply]` | 将选定插件目录复制到 `.agents/plugins/` 或 `~/.gemini/config/plugins/`，自动跳过 `.data`/`__pycache__` | 永不删除或移动源目录文件 |

## 3. 架构

```text
plugin-hub/
├── plugin.json
├── config.json              预设映射（off / balanced / eco / strict）与规则预算上限
├── rules/AGENTS.md          极简使用规则（2 条）
├── skills/plugin-hub/       子命令速查
├── scripts/plugin_hub.py    纯标准库管理工具
└── tests/                   单测
```

## 4. 测试

```bash
python3 -B plugin-hub/tests/test_plugin_hub.py
```
