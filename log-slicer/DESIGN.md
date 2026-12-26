# Log Slicer 插件设计文档

> 目标：把动辄数千行的构建/测试/运行日志压缩为去重后的结构化误差窗口，避免把无关栈帧灌满上下文。

## 1. 与 `context-diet` 的分工

- `context-diet` 拦截 `view_file` 按头部前 N 行截断；但日志的报错往往在尾部或散落于循环异常中。
- `log-slicer` 用纯只读 MCP 工具按异常签名聚合并只取业务栈帧与报错窗口，与 `context-diet` 互补。

## 2. 架构

```text
log-slicer/
├── plugin.json
├── mcp_config.json            Stdio MCP 服务（group_tracebacks / tail_errors / log_window）
├── config.json                文件体积上限与噪音帧路径特征
├── rules/AGENTS.md            大日志切片规则（2 条）
├── skills/log-slicer/         MCP 与 CLI 指南
├── scripts/log_slicer_mcp.py  纯标准库服务与 CLI
└── tests/                     单测
```

## 3. 测试

```bash
python3 -B log-slicer/tests/test_log_slicer.py
```
