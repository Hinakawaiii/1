# Session Memory 插件设计文档

> 目标：打通 `context-diet` 交接摘要的跨会话断点，并用零回合开销维护精简的项目级备忘。

## 1. 为什么 `context-diet` 需要这个搭档

`context-diet` 引导模型把交接写入 `<artifactDirectoryPath>/scratch/handoff.md`。但在 Antigravity 中，`artifactDirectoryPath` 按**会话**隔离，新会话会有全新的目录和 `conversationId`，导致旧会话的交接文件无法自动被新会话看到。

本插件用 `$PLUGIN_DATA` 按工作区路径哈希（`workspace_key`）做持久化桥接：
- 旧会话 `Stop` 时将 `scratch/handoff.md` 镜像到 `$PLUGIN_DATA/handoffs/<key>.{json,md}`。
- 同工作区新会话 `SessionStart` 时自动注入交接预览和持久化路径（过期时间默认 72 小时，同一 `conversationId` 不重复注入）。

## 2. 零回合延迟设计

本插件**不注册 `PreInvocation` 和 `PreToolUse`**，只在会话首尾（`SessionStart` / `Stop`）运行一次，对工具调用与每轮推理耗时零影响。注入内容严格受 `max_inject_chars`（默认 1400 字符）和 `max_notes_inject`（默认 10 条）限制，避免撑大首轮上下文。

## 3. 架构

```text
session-memory/
├── plugin.json
├── hooks.json                仅 SessionStart / Stop
├── config.json               TTL、注入字符上限、条数上限
├── rules/AGENTS.md           跨会话交接与备忘规范（3 条）
├── skills/session-memory/    CLI 增删改查指南
├── scripts/session_memory.py Hook 入口 + remember/list/forget/show-handoff CLI
└── tests/                    单测
```

## 4. 测试

```bash
python3 -B session-memory/tests/test_session_memory.py
```
