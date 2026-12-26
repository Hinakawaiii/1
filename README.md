# Astral Neko Prism & Antigravity 18 Plugins Suite

> [!NOTE]
> **AI 辅助完成备注 / AI-Assisted Note**：本仓库中的主题皮肤整理、全套 18 个效率与工程插件代码实现、MCP 服务脚本、主题预览图及文档均由 **AI 辅助完成**，并在本地实际使用与测试中持续调优。  
> *(The theme configuration, all 18 efficiency & engineering plugins, MCP servers, preview renders, unit tests, and documentation in this repository were **built with AI assistance** and refined through local testing.)*

<details id="lang-en">
<summary><strong>🇺🇸 English — Click here to switch / expand full English documentation (一键展开英文)</strong></summary>

## Overview

This repository provides a native dual-mode visual theme (**Astral Neko Prism**) alongside **18 lightweight companion plugins for Google Antigravity**, covering thinking speedup, quota protection, context dieting, execution flow tracking, MCP servers (code outline, log slicing, smart test routing, read-only SQLite/JSONL inspection), and security/quality gates.

> 🎨 **Theme Previews**: See the [Astral Neko / Cyber Neko / Starlight Idol previews gallery](#theme-previews) below (and [docs/THEME_GUIDE.md](./docs/THEME_GUIDE.md) for App / CLI / IDE details).

---

## 🧩 Plugins Overview (18 Total)

### 1. Core Efficiency & Guardrail Plugins (4)

| Plugin | Version | Mechanism | Purpose | Docs |
|---|---|---|---|---|
| **[fast-thinking](./fast-thinking/)** | `0.2.0` | Rules + Hooks | Adapts effort hints to task complexity, encourages parallel reads/searches, and emits convergence nudges on long tool loops (default turns `8` / `16`) | [DESIGN](./fast-thinking/DESIGN.md) |
| **[quota-guard](./quota-guard/)** | `0.2.0` | Rules + Hooks | Prevents redundant repeated reads/searches, failing command retry loops, and status polling; enforces `invoke_subagent` / `generate_image` budgets and soft turn nudges | [DESIGN](./quota-guard/DESIGN.md) |
| **[context-diet](./context-diet/)** | `0.1.0` | Rules + Hooks | Shrinks oversized file reads & noisy commands, discourages echoing context, and emits tiered `scratch/handoff.md` reminders based on transcript size | [DESIGN](./context-diet/DESIGN.md) |
| **[task-flow](./task-flow/)** | `0.1.0` | Hooks | Tracks tool status and plan checklists, appends redacted per-round timelines to `scratch/task_flow.md`, and supports `default` / `neko` / `ascii` icon sets | [DESIGN](./task-flow/DESIGN.md) |

### 2. MCP Tool Server Plugins (4, Zero Hook Latency)

| Plugin | Version | MCP Tools Provided | Purpose | Docs |
|---|---|---|---|---|
| **[code-outline](./code-outline/)** | `0.1.0` | `get_outline`, `read_symbol`, `search_symbols` | Extracts symbol outlines for Python AST, JS/TS, Go, Rust, Markdown, and JSON so lines are located before slicing | [DESIGN](./code-outline/DESIGN.md) |
| **[log-slicer](./log-slicer/)** | `0.1.0` | `group_tracebacks`, `tail_errors`, `log_window` | Extracts error blocks from large logs, deduplicates repeated tracebacks, and folds `site-packages`/`node_modules` noise frames | [DESIGN](./log-slicer/DESIGN.md) |
| **[smart-test-runner](./smart-test-runner/)** | `0.1.0` | `affected_tests`, `run_compact_tests` | Maps modified Python files to affected test suites via AST import graphs and runs targeted tests with compact failure summaries | [DESIGN](./smart-test-runner/DESIGN.md) |
| **[sqlite-lens](./sqlite-lens/)** | `0.1.0` | `inspect_schema`, `query_readonly`, `summarize_jsonl` | Strictly read-only (`mode=ro` + `query_only`) SQLite schema inspection, bounded queries, and JSONL summarization | [DESIGN](./sqlite-lens/DESIGN.md) |

### 3. Security Guard & Cross-Session Workflow Plugins (5)

| Plugin | Version | Mechanism | Purpose | Docs |
|---|---|---|---|---|
| **[safety-guard](./safety-guard/)** | `0.1.0` | Rules + Hooks | Guards against destructive Shell/Git commands, sensitive credential reads (`.env`/`*.pem`/`~/.ssh/*`), and hardcoded secrets | [DESIGN](./safety-guard/DESIGN.md) |
| **[scope-lock](./scope-lock/)** | `0.1.0` | Rules + Hooks | Enforces `read_only_paths` / `allowed_write_paths`, detects explicit no-delete/no-move constraints, and prevents drift on long turns | [DESIGN](./scope-lock/DESIGN.md) |
| **[git-hygiene](./git-hygiene/)** | `0.1.0` | Rules + Hooks | Blocks staging `.data/`/`__pycache__`/`*.pyc` artifacts, guards against `--no-verify` bypasses, and protects `main`/`master` commits | [DESIGN](./git-hygiene/DESIGN.md) |
| **[verify-gate](./verify-gate/)** | `0.1.0` | Rules + Hooks | Tracks edited code files per turn, runs syntax checks without `__pycache__` clutter, and nudges before stopping if edits are unverified | [DESIGN](./verify-gate/DESIGN.md) |
| **[session-memory](./session-memory/)** | `0.1.0` | Rules + Hooks | Uses only `SessionStart`/`Stop` (zero per-step latency) to bridge `context-diet` `handoff.md` summaries and workspace notes across sessions | [DESIGN](./session-memory/DESIGN.md) |

### 4. CLI Tooling & Suite Governance Plugins (5, Zero Hook Latency)

| Plugin | Version | Entry Script | Purpose | Docs |
|---|---|---|---|---|
| **[plugin-hub](./plugin-hub/)** | `0.1.0` | `plugin_hub.py` | Unified suite management: `doctor --bench` (rules budget + hook cold-start timing), `report` (metrics aggregation), `profile`, and `sync` | [DESIGN](./plugin-hub/DESIGN.md) |
| **[api-smoke](./api-smoke/)** | `0.1.0` | `api_smoke.py` | Waits for local `/health` readiness and executes declarative JSON HTTP contract suites with P50/P95 latency statistics | [DESIGN](./api-smoke/DESIGN.md) |
| **[dep-doctor](./dep-doctor/)** | `0.1.0` | `dep_doctor.py` | Audits Python AST imports against `requirements`/`pyproject` and detects unguarded Windows/POSIX platform modules | [DESIGN](./dep-doctor/DESIGN.md) |
| **[spec-sync](./spec-sync/)** | `0.1.0` | `spec_sync.py` | Checks Markdown relative links, compares `SKILL`/`README` docs against `argparse` AST flags, and summarizes plan checklist progress | [DESIGN](./spec-sync/DESIGN.md) |
| **[theme-studio](./theme-studio/)** | `0.1.0` | `theme_studio.py` | Audits theme WCAG contrast, verifies SVG safety/reduced-motion compliance, derives CLI/IDE JSONs from App themes, and packages zips | [DESIGN](./theme-studio/DESIGN.md) |

---

## 🚀 Installation & Usage

### 1. Install Theme Skin (Optional)
Follow [docs/THEME_GUIDE.md](./docs/THEME_GUIDE.md) to install the repository root as the `astral-neko-prism` theme plugin (or install CLI/IDE theme files standalone).

### 2. Install Functional Plugins (`plugin-hub sync` Recommended)
> [!IMPORTANT]
> Place each plugin subdirectory flat inside `~/.gemini/config/plugins/` (or workspace `.agents/plugins/`). Do **not** nest the entire repository root as a single functional plugin, or hooks/MCP configs in subdirectories may not be discovered.

- **Option A: One-command sync via `plugin_hub.py sync`**
  ```powershell
  # Preview first; append --apply to copy (pass --mcp-python python on Windows)
  python plugin-hub/scripts/plugin_hub.py sync --source . --target "$env:USERPROFILE\.gemini\config\plugins" --mcp-python python --apply
  ```
- **Option B: Manual batch copy (Windows PowerShell / macOS & Linux Bash)**
  ```powershell
  $dst = "$env:USERPROFILE\.gemini\config\plugins"
  New-Item -ItemType Directory -Force -Path $dst | Out-Null
  Get-ChildItem -Directory | Where-Object { Test-Path (Join-Path $_.FullName "plugin.json") } | ForEach-Object {
      Copy-Item -Recurse -Force $_.FullName (Join-Path $dst $_.Name)
  }
  ```
  ```bash
  mkdir -p ~/.gemini/config/plugins
  for d in */; do [ -f "${d}plugin.json" ] && cp -r "${d%/}" ~/.gemini/config/plugins/; done
  ```

After copying, confirm the plugins are enabled in **Antigravity → Plugins → Installed**: `skills/` and `rules/` take effect on the next turn, while `mcp_config.json` (the 4 MCP servers) and `SessionStart` hooks take effect on a new conversation or server restart.

### 3. Configuration, Preset Switching & Health Checks
- **Switch suite preset (`off` / `balanced` / `eco` / `strict`)**:
  ```bash
  python plugin-hub/scripts/plugin_hub.py profile balanced --root ~/.gemini/config/plugins --apply
  ```
- **Run suite health check & hook cold-start benchmark**:
  ```bash
  python plugin-hub/scripts/plugin_hub.py doctor --bench --root ~/.gemini/config/plugins
  ```
- **Aggregate `.data/metrics.jsonl` reports across plugins**:
  ```bash
  python plugin-hub/scripts/plugin_hub.py report --root ~/.gemini/config/plugins
  ```
- **Tuning & Environment Overrides**:
  - Edit any plugin's `config.json` for immediate effect (for example, raising `monitor_kb` in `context-diet/config.json` to `[1600, 2800, 3600]` avoids premature handoff warnings on large-context models).
  - Temporary env overrides: `QUOTA_GUARD_MODE`, `CONTEXT_DIET_MODE`, `TASK_FLOW_MODE`, and `TASK_FLOW_ICONS` (`default` / `neko` / `ascii`; see [THEME_INTEGRATION.md](./task-flow/THEME_INTEGRATION.md) for visual pairing with **Astral Neko Prism**).

### 4. Run All Unit Tests (Zero Third-Party Dependencies)
All 18 plugins include Python standard-library `unittest` suites runnable from the repo root:
```powershell
Get-ChildItem -Directory | Where-Object { Test-Path (Join-Path $_.FullName "tests") } | ForEach-Object {
    Write-Host "=== $($_.Name) ==="
    python -B -m unittest discover -s (Join-Path $_.FullName "tests") -v
}
```
```bash
for d in */; do [ -d "${d}tests" ] && echo "=== ${d%/} ===" && python3 -B -m unittest discover -s "${d}tests" -v; done
```

### 5. Windows & Antigravity 2.0 Compatibility Notes
- The 14 companion plugins are pre-adapted cross-platform: hook commands prioritize `python ... || python3 ...` (avoiding Windows Store `python3` stubs), hook/MCP scripts force UTF-8 `stdin`/`stdout` with ASCII-escaped JSON output, and `safety-guard`, `scope-lock`, and `git-hygiene` default to `SessionStart`/`Stop` in `hooks.json` (preventing host `PreToolUse` denials when `decision` is omitted) while retaining all rule guards and Python test coverage.
- The 4 core plugins (`fast-thinking`, `quota-guard`, `context-diet`, `task-flow`) keep their original commits; if deploying on Windows, apply the same `python`-first command priority and UTF-8 stdio handling as needed.

---

## Notes & License

- **AI-Assisted Completion**: Theme packaging, all 18 plugin implementations and unit tests, preview generation, and this README were **completed with AI assistance**.
- **License**: Open-sourced under the [MIT License](./LICENSE).

</details>

<details open id="lang-zh">
<summary><strong>🇨🇳 简体中文 — 默认展开，点击可一键折叠 / 切换（Click to collapse）</strong></summary>

## 简介

本仓库包含一套原生双模式视觉主题（**Astral Neko Prism**）以及 **18 个独立轻量化 Antigravity 配套插件**，覆盖效率提速、额度防护、上下文瘦身、执行流观测、代码大纲 / 日志切片 / 智能单测 / 只读数据库 MCP 服务以及安全与质量门禁。

> 🎨 **主题预览**：见页面下方 [主题皮肤预览图库](#theme-previews)（App / CLI / IDE 详细安装与说明见 [docs/THEME_GUIDE.md](./docs/THEME_GUIDE.md)）。

---

## 🧩 插件全览（共 18 个）

### 一、核心效率与护栏插件（4 个）

| 插件 | 版本 | 机制 | 核心用途 | 文档 |
|---|---|---|---|---|
| **[fast-thinking](./fast-thinking/)** | `0.2.0` | Rules + Hooks | 依据任务复杂度分级提示思考力度、鼓励并行读取/搜索，长调用链（默认第 `8` / `16` 轮）发出收敛提醒 | [DESIGN](./fast-thinking/DESIGN.md) |
| **[quota-guard](./quota-guard/)** | `0.2.0` | Rules + Hooks | 阻止重复只读/失败重试死循环与后台轮询，对 `invoke_subagent` / `generate_image` 做预算询问，长回合软提醒 | [DESIGN](./quota-guard/DESIGN.md) |
| **[context-diet](./context-diet/)** | `0.1.0` | Rules + Hooks | 控制读取体量与冗长命令输出、抑制回复复述，并按 transcript 大小分级提示写入 `scratch/handoff.md` | [DESIGN](./context-diet/DESIGN.md) |
| **[task-flow](./task-flow/)** | `0.1.0` | Hooks | 记录工具执行状态与计划清单，每回合追加脱敏时间线到 `scratch/task_flow.md`，内置 `default` / `neko` / `ascii` 图标集 | [DESIGN](./task-flow/DESIGN.md) |

### 二、MCP 工具服务插件（4 个，零 Hook 延迟）

| 插件 | 版本 | 提供 MCP 工具 | 核心用途 | 文档 |
|---|---|---|---|---|
| **[code-outline](./code-outline/)** | `0.1.0` | `get_outline`, `read_symbol`, `search_symbols` | 解析 Python AST、JS/TS、Go、Rust、Markdown、JSON 符号骨架，先定位行号再精读 | [DESIGN](./code-outline/DESIGN.md) |
| **[log-slicer](./log-slicer/)** | `0.1.0` | `group_tracebacks`, `tail_errors`, `log_window` | 大日志错误块提取、相似栈帧去重归并、折叠 `site-packages`/`node_modules` 噪音帧 | [DESIGN](./log-slicer/DESIGN.md) |
| **[smart-test-runner](./smart-test-runner/)** | `0.1.0` | `affected_tests`, `run_compact_tests` | 基于 Python AST 导入依赖图匹配受改动影响的单测文件，返回紧凑失败摘要 | [DESIGN](./smart-test-runner/DESIGN.md) |
| **[sqlite-lens](./sqlite-lens/)** | `0.1.0` | `inspect_schema`, `query_readonly`, `summarize_jsonl` | 严格只读（`mode=ro` + `query_only`）探查本地 SQLite 数据库表结构、采样查询与 JSONL 汇总 | [DESIGN](./sqlite-lens/DESIGN.md) |

### 三、安全守护与跨会话工作流插件（5 个）

| 插件 | 版本 | 机制 | 核心用途 | 文档 |
|---|---|---|---|---|
| **[safety-guard](./safety-guard/)** | `0.1.0` | Rules + Hooks | 防护破坏性 Shell/Git 命令、敏感文件（`.env`/`*.pem`/`~/.ssh/*`）读取与硬编码密钥写入 | [DESIGN](./safety-guard/DESIGN.md) |
| **[scope-lock](./scope-lock/)** | `0.1.0` | Rules + Hooks | 约束 `read_only_paths` / `allowed_write_paths`、自动识别“不删除/不移动”指令并防长对话目标漂移 | [DESIGN](./scope-lock/DESIGN.md) |
| **[git-hygiene](./git-hygiene/)** | `0.1.0` | Rules + Hooks | 阻断暂存 `.data/`/`__pycache__`/`*.pyc`、拦截 `--no-verify` 绕过并守护 `main`/`master` 分支提交 | [DESIGN](./git-hygiene/DESIGN.md) |
| **[verify-gate](./verify-gate/)** | `0.1.0` | Rules + Hooks | 追踪本轮修改过的代码文件，即时语法校验（零 `__pycache__` 污染），未验证编辑收尾前提醒 | [DESIGN](./verify-gate/DESIGN.md) |
| **[session-memory](./session-memory/)** | `0.1.0` | Rules + Hooks | 仅用 `SessionStart`/`Stop` 跨会话桥接 `context-diet` 的 `handoff.md` 与长期工作区备忘（零步骤延迟） | [DESIGN](./session-memory/DESIGN.md) |

### 四、CLI 工具链与套件治理插件（5 个，零 Hook 延迟）

| 插件 | 版本 | 入口脚本 | 核心用途 | 文档 |
|---|---|---|---|---|
| **[plugin-hub](./plugin-hub/)** | `0.1.0` | `plugin_hub.py` | 套件统一管理：`doctor --bench`（规则体量 + Hook 冷启动压测）、`report`（指标汇总）、`profile`、`sync` | [DESIGN](./plugin-hub/DESIGN.md) |
| **[api-smoke](./api-smoke/)** | `0.1.0` | `api_smoke.py` | 等待本地 `/health` 就绪并运行声明式 JSON HTTP 契约测试与 P50/P95 延迟统计 | [DESIGN](./api-smoke/DESIGN.md) |
| **[dep-doctor](./dep-doctor/)** | `0.1.0` | `dep_doctor.py` | 审计 Python AST 导入与 `requirements`/`pyproject` 漂移，排查未保护的 Windows/POSIX 专属模块 | [DESIGN](./dep-doctor/DESIGN.md) |
| **[spec-sync](./spec-sync/)** | `0.1.0` | `spec_sync.py` | 校验 Markdown 本地相对路径断链、对比 `SKILL`/`README` 文档与 `argparse` 参数漂移及计划进度 | [DESIGN](./spec-sync/DESIGN.md) |
| **[theme-studio](./theme-studio/)** | `0.1.0` | `theme_studio.py` | 主题 WCAG 对比度审计、SVG 安全与无障碍检查、App→CLI/IDE 三端派生与 zip 发行打包 | [DESIGN](./theme-studio/DESIGN.md) |

---

## 🚀 安装与使用方法

### 1. 安装主题皮肤（可选）
按 [docs/THEME_GUIDE.md](./docs/THEME_GUIDE.md) 将根目录作为 `astral-neko-prism` 安装（或单独安装 CLI/IDE 主题文件）。

### 2. 安装功能插件（推荐使用 `plugin-hub sync`）
> [!IMPORTANT]
> 请将各个插件子目录平铺放入 `~/.gemini/config/plugins/`（或工作区 `.agents/plugins/`），**不要**把整个仓库根文件夹当作单个功能插件嵌套安装。

- **方式 A：使用 `plugin_hub.py sync` 一键安装**
  ```powershell
  # 先预览安装计划，确认后追加 --apply（Windows 建议携带 --mcp-python python）
  python plugin-hub/scripts/plugin_hub.py sync --source . --target "$env:USERPROFILE\.gemini\config\plugins" --mcp-python python --apply
  ```
- **方式 B：手动批量复制（Windows PowerShell / macOS & Linux Bash）**
  ```powershell
  $dst = "$env:USERPROFILE\.gemini\config\plugins"
  New-Item -ItemType Directory -Force -Path $dst | Out-Null
  Get-ChildItem -Directory | Where-Object { Test-Path (Join-Path $_.FullName "plugin.json") } | ForEach-Object {
      Copy-Item -Recurse -Force $_.FullName (Join-Path $dst $_.Name)
  }
  ```
  ```bash
  mkdir -p ~/.gemini/config/plugins
  for d in */; do [ -f "${d}plugin.json" ] && cp -r "${d%/}" ~/.gemini/config/plugins/; done
  ```

安装后请在 **Antigravity → Plugins → Installed** 中确认各插件处于启用状态：`skills/` 与 `rules/` 会在下一轮对话即时加载，`mcp_config.json`（4 个 MCP 服务）与 `SessionStart` 钩子在新开会话或重启服务端后接入。

### 3. 日常配置、Preset 切换与体检
- **统一切换配置档位（`off` / `balanced` / `eco` / `strict`）**：
  ```bash
  python plugin-hub/scripts/plugin_hub.py profile balanced --root ~/.gemini/config/plugins --apply
  ```
- **体检与 Hook 冷启动耗时测量**：
  ```bash
  python plugin-hub/scripts/plugin_hub.py doctor --bench --root ~/.gemini/config/plugins
  ```
- **汇总各插件 `.data/metrics.jsonl` 收益报告**：
  ```bash
  python plugin-hub/scripts/plugin_hub.py report --root ~/.gemini/config/plugins
  ```
- **常用环境变量 / 配置微调**：
  - 支持修改任意插件的 `config.json`（如将 `context-diet/config.json` 的 `monitor_kb` 调高至 `[1600, 2800, 3600]`，避免大上下文窗口模型过早触发交接告警）。
  - 支持通过 `QUOTA_GUARD_MODE`、`CONTEXT_DIET_MODE`、`TASK_FLOW_MODE`、`TASK_FLOW_ICONS`（`default` / `neko` / `ascii`，与 **Astral Neko Prism** 视觉搭配详见 [THEME_INTEGRATION.md](./task-flow/THEME_INTEGRATION.md)）临时覆盖。

### 4. 运行全部单元测试（零第三方依赖）
仓库中全部 18 个插件均自带标准库 `unittest` 套件，可在仓库根目录验证：
```powershell
Get-ChildItem -Directory | Where-Object { Test-Path (Join-Path $_.FullName "tests") } | ForEach-Object {
    Write-Host "=== $($_.Name) ==="
    python -B -m unittest discover -s (Join-Path $_.FullName "tests") -v
}
```
```bash
for d in */; do [ -d "${d}tests" ] && echo "=== ${d%/} ===" && python3 -B -m unittest discover -s "${d}tests" -v; done
```

### 5. Windows 与 Antigravity 2.0 兼容性说明
- 新增的 14 个配套插件已默认采用跨平台适配：Hook 命令优先调用 `python ... || python3 ...`（规避 Windows Store `python3` 空占位符），脚本与 MCP 入口统一强制 UTF-8 `stdin`/`stdout` 与纯 ASCII JSON 转义输出；`safety-guard`、`scope-lock`、`git-hygiene` 默认在 `hooks.json` 中仅启用 `SessionStart`/`Stop`（避免早期宿主要求 `PreToolUse` 返回 `decision` 时触发拒止），其规则护栏与全部单测逻辑均完整保留。
- 核心 4 插件（`fast-thinking`、`quota-guard`、`context-diet`、`task-flow`）保留原始提交版本，如在 Windows 环境部署使用建议参考同样方式做 `python` 命令优先及 UTF-8 适配。

---

## 备注与许可

- **AI 辅助完成**：本仓库内的皮肤配置文件整理、18 个功能插件的代码与测试用例编写、主题预览生成以及 README 文档均由 **AI 辅助完成**。
- **许可证**：基于 [MIT License](./LICENSE) 开源。

</details>

---

<a id="theme-previews"></a>

## 🎨 主题皮肤预览 / Theme Previews (Astral Neko Prism `v1.0.0`)

包含 **Astral Neko**、**Cyber Neko**、**Starlight Idol** 三组共 6 套日/夜配色（App / CLI / IDE 三端全覆盖，纯 CSS 动画壁纸，零 `<script>`，WCAG AA 对比度校验通过）。详情见 [docs/THEME_GUIDE.md](./docs/THEME_GUIDE.md)。  
*(Three paired Dark/Light presets covering App / CLI / IDE with pure-CSS animated SVG wallpapers, zero `<script>`, and WCAG AA contrast compliance. See [docs/THEME_GUIDE.md](./docs/THEME_GUIDE.md).)*

| 预设 / Preset | 夜间模式 / Dark | 日间模式 / Light |
|---|---|---|
| **Astral Neko** | ![Astral Neko Night](./docs/previews/astral-neko-night.png) | ![Astral Neko Day](./docs/previews/astral-neko-day.png) |
| **Cyber Neko** | ![Cyber Neko Night](./docs/previews/cyber-neko-night.png) | ![Cyber Neko Day](./docs/previews/cyber-neko-day.png) |
| **Starlight Idol** | ![Starlight Idol Night](./docs/previews/starlight-idol-night.png) | ![Starlight Idol Day](./docs/previews/starlight-idol-day.png) |
