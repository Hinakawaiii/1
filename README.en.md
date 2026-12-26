# Astral Neko Prism & Antigravity 18-Plugin Suite

**Language / 语言：** [🇨🇳 简体中文](./README.md) | 🇺🇸 **English**

> [!NOTE]
> **AI-Assisted Note**: The theme configuration, all 18 efficiency and engineering plugins, MCP server scripts, preview renders, unit tests, and documentation in this repository were **completed with AI assistance** and refined through real local usage and verification.

This repository provides a native dual-mode visual theme (**Astral Neko Prism**) alongside **18 lightweight companion plugins for Google Antigravity**, covering thinking speedup, quota protection, context dieting, execution flow tracking, MCP servers (code outline, log slicing, smart test routing, read-only SQLite/JSONL inspection), and security/quality gates.

---

## 🎨 Theme Previews (Astral Neko Prism `v1.0.0`)

Includes 3 presets across 6 Dark/Light themes (**Astral Neko**, **Cyber Neko**, **Starlight Idol**), covering App, CLI, and IDE with pure-CSS animated SVG wallpapers, zero `<script>`, and verified WCAG AA contrast. See [THEME_GUIDE.md](./docs/THEME_GUIDE.md).

| Preset | Dark Mode | Light Mode |
|---|---|---|
| **Astral Neko** | ![Astral Neko Night](./docs/previews/astral-neko-night.png) | ![Astral Neko Day](./docs/previews/astral-neko-day.png) |
| **Cyber Neko** | ![Cyber Neko Night](./docs/previews/cyber-neko-night.png) | ![Cyber Neko Day](./docs/previews/cyber-neko-day.png) |
| **Starlight Idol** | ![Starlight Idol Night](./docs/previews/starlight-idol-night.png) | ![Starlight Idol Day](./docs/previews/starlight-idol-day.png) |

---

## 🧩 Plugins Overview (18 Total)

### 1. Core Efficiency & Guardrail Plugins (4)

| Plugin | Version | Mechanism | Purpose | Docs |
|---|---|---|---|---|
| **[fast-thinking](./fast-thinking/)** | `0.2.0` | Rules + Hooks | Adapts effort hints by task complexity, encourages parallel reads/searches, and emits convergence nudges on long call loops (default turns `8` / `16`) | [DESIGN](./fast-thinking/DESIGN.md) |
| **[quota-guard](./quota-guard/)** | `0.2.0` | Rules + Hooks | Prevents redundant repeated reads/searches, failing command retry loops, and background polling; enforces `invoke_subagent` / `generate_image` budgets and soft turn nudges | [DESIGN](./quota-guard/DESIGN.md) |
| **[context-diet](./context-diet/)** | `0.1.0` | Rules + Hooks | Shrinks oversized reads & noisy commands, discourages context echoing, and emits tiered `scratch/handoff.md` handoff reminders based on transcript size | [DESIGN](./context-diet/DESIGN.md) |
| **[task-flow](./task-flow/)** | `0.1.0` | Hooks | Tracks tool status and plan checklists, appends redacted per-round timelines to `scratch/task_flow.md`, and supports `default` / `neko` / `ascii` icon sets | [DESIGN](./task-flow/DESIGN.md) |

### 2. MCP Tool Server Plugins (4, Zero Hook Latency)

| Plugin | Version | MCP Tools Provided | Purpose | Docs |
|---|---|---|---|---|
| **[code-outline](./code-outline/)** | `0.1.0` | `get_outline`, `read_symbol`, `search_symbols` | Extracts symbol outlines for Python AST, JS/TS, Go, Rust, Markdown, and JSON so line ranges are located before reading | [DESIGN](./code-outline/DESIGN.md) |
| **[log-slicer](./log-slicer/)** | `0.1.0` | `group_tracebacks`, `tail_errors`, `log_window` | Extracts error blocks from large logs, deduplicates repeated tracebacks, and folds `site-packages`/`node_modules` noise frames | [DESIGN](./log-slicer/DESIGN.md) |
| **[smart-test-runner](./smart-test-runner/)** | `0.1.0` | `affected_tests`, `run_compact_tests` | Maps modified Python modules to affected test files via AST import graphs and runs targeted tests with compact failure summaries | [DESIGN](./smart-test-runner/DESIGN.md) |
| **[sqlite-lens](./sqlite-lens/)** | `0.1.0` | `inspect_schema`, `query_readonly`, `summarize_jsonl` | Strictly read-only (`mode=ro` + `query_only`) inspection of local SQLite schemas, bounded queries, and JSONL summarization | [DESIGN](./sqlite-lens/DESIGN.md) |

### 3. Security Guard & Cross-Session Workflow Plugins (5)

| Plugin | Version | Mechanism | Purpose | Docs |
|---|---|---|---|---|
| **[safety-guard](./safety-guard/)** | `0.1.0` | Rules + Hooks | Protects against destructive Shell/Git commands, sensitive credential access (`.env`/`*.pem`/`~/.ssh/*`), and hardcoded secrets | [DESIGN](./safety-guard/DESIGN.md) |
| **[scope-lock](./scope-lock/)** | `0.1.0` | Rules + Hooks | Enforces `read_only_paths` / `allowed_write_paths`, auto-detects no-delete/no-move user constraints, and prevents long-turn goal drift | [DESIGN](./scope-lock/DESIGN.md) |
| **[git-hygiene](./git-hygiene/)** | `0.1.0` | Rules + Hooks | Blocks staging `.data/`/`__pycache__`/`*.pyc` artifacts, guards against `--no-verify` bypasses, and protects `main`/`master` commits | [DESIGN](./git-hygiene/DESIGN.md) |
| **[verify-gate](./verify-gate/)** | `0.1.0` | Rules + Hooks | Tracks edited code files per turn, performs syntax checks without `__pycache__` clutter, and nudges before stopping if edits are unverified | [DESIGN](./verify-gate/DESIGN.md) |
| **[session-memory](./session-memory/)** | `0.1.0` | Rules + Hooks | Uses only `SessionStart`/`Stop` (zero per-step latency) to bridge `context-diet` `handoff.md` summaries and workspace notes across sessions | [DESIGN](./session-memory/DESIGN.md) |

### 4. CLI Tooling & Suite Governance Plugins (5, Zero Hook Latency)

| Plugin | Version | Entry Script | Purpose | Docs |
|---|---|---|---|---|
| **[plugin-hub](./plugin-hub/)** | `0.1.0` | `plugin_hub.py` | Unified suite management: `doctor --bench` (rules budget + hook cold-start timing), `report` (metrics aggregation), `profile`, and `sync` | [DESIGN](./plugin-hub/DESIGN.md) |
| **[api-smoke](./api-smoke/)** | `0.1.0` | `api_smoke.py` | Waits for local `/health` readiness and executes declarative JSON HTTP contract suites with P50/P95 latency stats | [DESIGN](./api-smoke/DESIGN.md) |
| **[dep-doctor](./dep-doctor/)** | `0.1.0` | `dep_doctor.py` | Audits Python AST imports against `requirements`/`pyproject` and flags unguarded Windows/POSIX platform modules | [DESIGN](./dep-doctor/DESIGN.md) |
| **[spec-sync](./spec-sync/)** | `0.1.0` | `spec_sync.py` | Validates relative Markdown links, compares `SKILL`/`README` docs against `argparse` AST flags, and summarizes plan checklist progress | [DESIGN](./spec-sync/DESIGN.md) |
| **[theme-studio](./theme-studio/)** | `0.1.0` | `theme_studio.py` | Audits theme WCAG contrast, verifies SVG safety/reduced-motion compliance, derives CLI/IDE themes from App themes, and builds distribution zips | [DESIGN](./theme-studio/DESIGN.md) |

---

## 🚀 Installation & Usage

### 1. Install Theme Skin (Optional)
Follow [docs/THEME_GUIDE.md](./docs/THEME_GUIDE.md) to install the repository root as `astral-neko-prism` (or install CLI/IDE theme files standalone).

### 2. Install Functional Plugins (`plugin-hub sync` Recommended)
> [!IMPORTANT]
> Place each plugin subdirectory flat inside `~/.gemini/config/plugins/` (or workspace `.agents/plugins/`). Do **not** nest the entire repository root folder as a single functional plugin, or hooks/MCP configs inside subdirectories may not be discovered.

- **Option A: One-command sync with `plugin_hub.py sync`**
  ```powershell
  # Preview first, then append --apply (pass --mcp-python python on Windows)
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

After installation, confirm the plugins are enabled in **Antigravity → Plugins → Installed**: `skills/` and `rules/` load on the next turn, while `mcp_config.json` (the 4 MCP servers) and `SessionStart` hooks take effect on a new conversation or server restart.

### 3. Configuration, Preset Switching & Health Checks
- **Switch suite preset (`off` / `balanced` / `eco` / `strict`)**:
  ```bash
  python plugin-hub/scripts/plugin_hub.py profile balanced --root ~/.gemini/config/plugins --apply
  ```
- **Run health check & hook cold-start benchmark**:
  ```bash
  python plugin-hub/scripts/plugin_hub.py doctor --bench --root ~/.gemini/config/plugins
  ```
- **Aggregate `.data/metrics.jsonl` reports across plugins**:
  ```bash
  python plugin-hub/scripts/plugin_hub.py report --root ~/.gemini/config/plugins
  ```
- **Tuning & Environment Overrides**:
  - Edit any plugin's `config.json` directly for immediate effect (for example, raising `monitor_kb` in `context-diet/config.json` to `[1600, 2800, 3600]` avoids premature handoff warnings on large-context models).
  - Temporary env overrides: `QUOTA_GUARD_MODE`, `CONTEXT_DIET_MODE`, `TASK_FLOW_MODE`, and `TASK_FLOW_ICONS` (`default` / `neko` / `ascii`; see [THEME_INTEGRATION.md](./task-flow/THEME_INTEGRATION.md) for visual pairing with **Astral Neko Prism**).

### 4. Run All Unit Tests (Zero Third-Party Dependencies)
All 18 plugins ship with Python standard-library `unittest` suites runnable from the repository root:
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
- The 14 companion plugins are pre-adapted cross-platform: hook commands prioritize `python ... || python3 ...` (avoiding Windows Store `python3` stubs), hook and MCP entrypoints enforce UTF-8 `stdin`/`stdout` and pure ASCII JSON escaping, and `safety-guard`, `scope-lock`, and `git-hygiene` default to `SessionStart`/`Stop` in `hooks.json` (preventing host `PreToolUse` denials when `decision` is omitted) while preserving all rule guards and Python test logic.
- The 4 core plugins (`fast-thinking`, `quota-guard`, `context-diet`, `task-flow`) retain their original commits; on Windows, apply the same `python`-first command priority and UTF-8 stdio handling if needed.

---

## Notes & License

- **AI-Assisted Completion**: Theme asset packaging, all 18 plugin implementations and unit tests, theme preview generation, and this README were **completed with AI assistance**.
- **License**: Released under the [MIT License](./LICENSE).
