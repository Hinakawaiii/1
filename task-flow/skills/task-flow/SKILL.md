---
name: task-flow
description: Configure or read the task-flow plugin (detail level, icon set, timeline file). Use when the user asks to show more/less progress detail, change the progress icons, or see what the agent did in the last turn.
---

# Task Flow 配置与查看

配置：`$PLUGIN_ROOT/config.json`，每次钩子调用重读，改完即生效。环境变量 `TASK_FLOW_MODE`、`TASK_FLOW_ICONS` 可临时覆盖。

## 详细程度（mode）
- `off`：不显示。
- `compact`：每轮一行（调用数、类别分布、失败数、用时）+ 计划清单。
- `detailed`（默认）：每轮一张表，最多 8 行（状态、工具、对象、耗时/错误）+ 计划清单。
- `verbose`：最多 20 行，并在新回合开头回顾上一回合。

## 图标（icon_set）
`default`（emoji）、`neko`（与 Astral Neko Prism 主题气质一致的符号）、`ascii`（纯文本，无字体依赖）。

## 完整时间线
每个回合结束时追加到 `<artifactDirectoryPath>/scratch/task_flow.md`（>200KB 单代轮转）。用户想看"刚才都做了什么"时，读取该文件末尾的一节并转述，不要重放整个文件。

## 每个调用的耗时
默认钩子只有 `PostToolUse`，因此只显示每轮耗时。需要逐调用耗时：把 `hooks.full.json` 的内容替换 `hooks.json`（多一个 `PreToolUse` 钩子，每次工具调用多一次进程启动）。

## 隐私
对象列（命令、路径）会按 `redact_patterns` 脱敏并截断到 60 字符；时间线文件同样脱敏。工具输出内容钩子不可见，因此不会出现在显示里。
