# Astral Neko Prism & Antigravity 效率插件套件

> [!NOTE]
> **AI 辅助声明**：本仓库中的插件架构设计、钩子（Hooks）脚本、单元测试及说明文档均由 **AI 辅助完成**，并结合真实使用反馈持续微调优化。

本仓库包含一套原生定制主题皮肤（**Astral Neko Prism**）以及 **4 个独立轻量化效率插件**（`fast-thinking`、`quota-guard`、`context-diet`、`task-flow`），专为 Google Antigravity（App / CLI / IDE）设计，用于提升思考响应速度、减少无效额度消耗、控制上下文体积并可视化任务执行流。

---

## 目录导航

| 组件 / 目录 | 版本 | 类型 | 核心用途 | 详细文档 |
|---|---|---|---|---|
| **Astral Neko Prism**（根目录） | `1.0.0` | 主题插件 | 定制双主角星光/赛博猫主题（3 组预设 × 日/夜共 6 套配色 + 纯 CSS 动画壁纸，覆盖 App / CLI / IDE） | [THEME_GUIDE.md](./docs/THEME_GUIDE.md) |
| **[fast-thinking](./fast-thinking/)** | `0.2.0` | 效率插件 | 按任务复杂度分级提示思考力度、引导并行工具调用，并对长调用循环发出收敛提醒 | [DESIGN.md](./fast-thinking/DESIGN.md) |
| **[quota-guard](./quota-guard/)** | `0.2.0` | 守护插件 | 防止重复只读/搜索、连续失败重试与后台轮询，提供子代理/生图预算确认及长回合软提醒 | [DESIGN.md](./quota-guard/DESIGN.md) |
| **[context-diet](./context-diet/)** | `0.1.0` | 上下文插件 | 控制大文件读取与冗长命令输出体量、抑制复述，并按对话体量分级提醒生成 `handoff.md` 交接摘要 | [DESIGN.md](./context-diet/DESIGN.md) |
| **[task-flow](./task-flow/)** | `0.1.0` | 观测插件 | 追踪每轮工具调用与计划清单，按轮输出脱敏时间线至 `scratch/task_flow.md`，支持 `neko` 等多套图标 | [DESIGN.md](./task-flow/DESIGN.md) |

---

## 各插件用途与特性

### 1. Astral Neko Prism（主题皮肤）
- **定位**：纯数据驱动的 Antigravity 视觉主题插件（零 `<script>`、支持 `prefers-reduced-motion`、通过 WCAG AA 对比度校验）。
- **预设主题**：`Astral Neko`、`Cyber Neko`、`Starlight Idol` 各配 Dark/Light 双模式，具体安装与三端配色说明见 [docs/THEME_GUIDE.md](./docs/THEME_GUIDE.md)。

### 2. `fast-thinking`（提速与防过度思考）
- **核心机制**：仅通过 `rules/` 规则与 `SessionStart` / `PreInvocation` 钩子提示工作（不篡改底层模型推理参数）。
- **能力亮点**：
  - 区分简单操作与架构/排障类复杂任务，提示按难度分配思考量；
  - 鼓励互不依赖的只读/搜索调用同一轮并行发出；
  - 在 `nudge_at` 达到阈值（默认第 `8` / `16` 次模型调用）时发送收敛提醒。
- **模式**：`off` | `balanced`（默认） | `aggressive`（阈值提前至 `5` / `10` / `16`）。

### 3. `quota-guard`（防浪费与额度保护）
- **核心机制**：通过规则与 Hooks 对“低价值重复消耗”进行提醒或拦截（按调用次数与预算统计）。
- **能力亮点**：
  - **去重 / 失败重试 / 轮询防护**：避免无修改后的重复只读、连续失败命令行死循环或反复查询后台状态；
  - **成本预算**：限制单次对话默认 `invoke_subagent`（默认 `6`）与 `generate_image`（默认 `5`）预算，超限前询问确认；
  - **软硬上限**：`balanced` 模式下第 `40` 次模型调用起柔声提醒收口（不硬中断）；`strict` 模式第 `25` 次提醒、第 `80` 次硬终止。
- **临时环境变量**：`QUOTA_GUARD_MODE=off|balanced|strict`。

### 4. `context-diet`（上下文瘦身与交接提醒）
- **核心机制**：从“输入体量”、“回复习惯”与“会话生命周期”三方面控制上下文膨胀。
- **能力亮点**：
  - **大文件与命令控制**：约束超大只读范围（默认分页读取），自动为无限制的 `git log` 追加 `-n 50`、为 `pip install` 追加 `-q`；
  - **分级成长监控**：依据 transcript 文件大小触发 3 级提醒，第 2/3 级引导把进展与关键文件写入 `scratch/handoff.md` 以便无缝开新会话；
  - **抑制复述**：规则要求结论优先，不反复粘贴大段源码或日志。
- **模式与环境变量**：支持 `off` | `balanced`（默认） | `aggressive`；可通过 `CONTEXT_DIET_MODE` 临时覆盖，亦可直接修改 [`context-diet/config.json`](./context-diet/config.json) 中的 `monitor_kb`（如调高至 `[1600, 2800, 3600]` 避免高上限模型过早告警）。

### 5. `task-flow`（执行进度流与时间线记录）
- **核心机制**：借助 `PostToolUse` 与 `Stop` 钩子记录模型工具执行轨迹，并将密钥/Token 按正则自动脱敏。
- **能力亮点**：
  - **四档细节**：`off` | `compact`（单行摘要）| `detailed`（默认表格，最多 8 行）| `verbose`（最多 20 行 + 跨轮回顾）；
  - **图标主题联动**：支持 `default`、`neko`（星光/猫猫风格符号，与 **Astral Neko Prism** 视觉一致）与 `ascii`；
  - **完整时间线**：每轮结束自动追加至 `<artifactDirectoryPath>/scratch/task_flow.md`（超 200KB 自动轮转）。
  - **逐调用耗时 / 主题打包**：如需精确记录每次工具调用耗时，可用 [`hooks.full.json`](./task-flow/hooks.full.json) 替换 [`hooks.json`](./task-flow/hooks.json)；如需与主题同包分发，可使用 [`integrate/bundle_into_theme.py`](./task-flow/integrate/bundle_into_theme.py)（分析见 [THEME_INTEGRATION.md](./task-flow/THEME_INTEGRATION.md)）。
- **临时环境变量**：`TASK_FLOW_MODE`、`TASK_FLOW_ICONS=default|neko|ascii`。

---

## 安装与使用方法

### 1. 安装功能插件（Antigravity）
> [!IMPORTANT]
> 本仓库根目录本身是 `astral-neko-prism` 主题插件；请将需要的**子插件目录分别复制**到全局插件目录（或工作区 `.agents/plugins/`），不要把整个仓库根文件夹当作单个功能插件来嵌套放置，以免功能钩子未被发现。

- **Windows（PowerShell）**：
  ```powershell
  $pluginsRoot = "$env:USERPROFILE\.gemini\config\plugins"
  New-Item -ItemType Directory -Force -Path $pluginsRoot | Out-Null
  foreach ($p in @("fast-thinking", "quota-guard", "context-diet", "task-flow")) {
      Copy-Item -Recurse -Force ".\$p" "$pluginsRoot\$p"
  }
  ```
- **macOS / Linux（Bash）**：
  ```bash
  mkdir -p ~/.gemini/config/plugins
  cp -r fast-thinking quota-guard context-diet task-flow ~/.gemini/config/plugins/
  ```
安装后在 **Antigravity → Plugins → Installed** 中确认插件处于启用状态；`skills/` 与 `rules/` 通常在下一次轮次即载入，`SessionStart` 钩子在新开会话时生效。

### 2. 日常配置与调优
- **即时生效**：每个插件目录下的 `config.json` 在每次钩子触发时都会重新读取，调整模式（`mode`）、阈值（`monitor_kb` / `budgets` / `nudge_at`）或图标集后保存即生效，无需重启软件。
- **运行指标**：开启 `"metrics": true` 后，执行日志保存在各自插件的 `.data/metrics.jsonl`（或 `$PLUGIN_DATA/metrics.jsonl`）中，便于量化对比效果。

### 3. 运行单元测试
各插件均自带 Python 标准库单元测试（零第三方依赖），可在仓库根目录运行验证：
```bash
python -B -m unittest discover -s fast-thinking/tests -v
python -B -m unittest discover -s quota-guard/tests -v
python -B -m unittest discover -s context-diet/tests -v
python -B -m unittest discover -s task-flow/tests -v
```
*(若在 Windows 下未配置 `python3` 别名或遇到旧版宿主差异，建议将 `hooks.json` 中命令优先调整为 `python ... || python3 ...`，并确保脚本入口以 UTF-8 读写 `stdin`/`stdout`。)*

---

## 备注与许可

- **AI 辅助完成**：本仓库内的皮肤配置文件整理、4 个功能插件代码实现、测试用例以及 README 文档均采用 **AI 辅助编写与审阅验证**。
- **许可证**：基于 [MIT License](./LICENSE) 开源。
