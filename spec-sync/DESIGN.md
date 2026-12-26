# Spec Sync 插件设计文档

> 目标：在代码与计划频繁迭代时，自动发现失效文档链接、过时 CLI 参数示例与脱节的进度看板。

## 1. 机制与边界

- **断链检查（`links`）**：扫描 Markdown 与 `<img>` 相对路径引用（忽略代码围栏内示例与外链），核对相对于文档目录或仓库根的路径是否存在。
- **CLI 漂移检查（`cli-drift`）**：用标准库 `ast` 提取 `argparse` 脚本的 `--flag` 定义，对比文档里对应脚本命令行中出现的 `--flag`，定位已失效的参数文档。若工具采用自定义 `sys.argv` 解析或 `click`/`typer`，暂不纳入静态对比。
- **计划汇总（`plans`）**：统计 `docs/plans/`、`docs/specs/`、`README.md`、`TODO.md` 中的复选框与状态行完成度。

## 2. 架构

```text
spec-sync/
├── plugin.json
├── config.json         扫描忽略目录与计划目录配置
├── rules/AGENTS.md     文档对齐规则（2 条）
├── skills/spec-sync/   子命令速查
├── scripts/spec_sync.py 纯标准库检测器
└── tests/              单测
```

## 3. 测试

```bash
python3 -B spec-sync/tests/test_spec_sync.py
```
