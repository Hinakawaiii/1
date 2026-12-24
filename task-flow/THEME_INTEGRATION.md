# 把 Task Flow 融入主题皮肤：可行性分析

> 对象：本仓库根目录的 **Astral Neko Prism** 主题插件（`plugin.json` + `themes/` `ide-themes/` `cli-themes/` `assets/` `docs/THEME_GUIDE.md`）。
> 结论先行：**可以融合，但"融合"只有两种真实可行的含义；推荐保持两个独立插件 + 提供可选打包脚本。**

## 1. 现有主题皮肤是什么（读取仓库得出）

| 部分 | 内容 | 能力 |
|---|---|---|
| `themes/*.json`（6 个） | `id/label/mode`、`seeds`（背景、前景、主色、卡片、边框、成功/警告/错误色等）、`syntax`（18 个语法色）、`wallpapers`（home/chat/chatColumn 的 SVG） | App 主题：纯数据 |
| `cli-themes/*.json`（6 个） | `colors` 含 `userFg agentFg toolFg taskFg errorFg addFg removeFg…`，`code` 语法色 | CLI 主题：纯数据 |
| `ide-themes/*.json`（6 个） | VS Code 颜色主题 | IDE：纯数据 |
| `assets/*.svg` | 纯 CSS 动画壁纸，无 `<script>`、无外链，支持 `prefers-reduced-motion` | 静态/动画背景 |
| `plugin.json` | 名称、版本、`logo`、`keywords`、`suggestedPrompts` | 插件清单 |

**关键事实**：主题文件全是**数据**（颜色与壁纸路径），没有任何执行逻辑，也没有"自定义组件/面板"的声明方式。主题只能改变宿主已有 UI 元素的外观，不能新增 UI 元素。

## 2. 三种"融合"的可行性

### A. 同包分发（可行，已验证）
`plugins.md` 说明：插件是 skills/rules/hooks/MCP 的**打包单元**，`hooks.json` 放在插件根即被加载。Astral Neko Prism 本身就是插件，所以可以把 task-flow 的 `hooks.json` + 脚本放进同一个插件，一次安装得到"皮肤 + 流程显示"。

我写了 [`integrate/bundle_into_theme.py`](./integrate/bundle_into_theme.py) 并在**主题文件的临时副本**上跑通：
- 只新增 `hooks.json`、`task-flow/scripts/task_flow.py`、`task-flow/config.json`；已有 `hooks.json` 则合并；不碰 `plugin.json`、`themes/`、`assets/` 等任何已有文件；
- 钩子命令路径自动改写为 `./task-flow/scripts/task_flow.py`，在插件根目录下实测可运行；
- 支持 `--dry-run`（只打印计划）、`--full`（含逐调用耗时）、`--force`；5 个测试覆盖。

**代价**：
1. 启用/禁用是整包的——只想要皮肤的用户也会被装上钩子（每次工具调用额外进程启动 + 延迟），无法单独关；
2. 主题插件的定位（纯视觉、无脚本、"Script-Free"）会被打破；`THEME_GUIDE.md` 中的"零 `<script>`"承诺只针对 SVG，但用户心理预期仍会变；
3. 版本耦合：流程显示的修复要跟着主题发版；
4. 需要改动主题仓库根目录（新增 `hooks.json` 等）——**本次没有做**，由你决定。

### B. 视觉风格对齐（可行，已部分实现）
- task-flow 的 `icon_set: "neko"` 使用 ✦ ➤ ◌ >_ 🐱 等符号，与主题的星光/赛博猫气质一致；`ascii` 作为无字体依赖的兜底。
- **做不到**：让流程显示使用主题的 `taskFg/toolFg/errorFg` 等颜色。原因：流程显示走 `user_markdown`（markdown），markdown 不携带十六进制色；颜色只会在**宿主自己渲染**的元素（如 CLI 里的任务/工具行）上随主题变化。
- **做不到**：钩子读取当前激活的主题。钩子载荷（`conversationId`、`workspacePaths`、`modelName`…）不含主题信息，所以无法"自动匹配主题选图标"，只能手动设置 `icon_set` 或 `TASK_FLOW_ICONS`。

### C. 把流程画进主题壁纸（不可行）
壁纸是静态 SVG（CSS 动画），渲染时没有数据通道，也没有脚本；无法显示动态任务进度。想要这种效果需要宿主新增能力（见第 4 节）。

## 3. 推荐方案

| 选择 | 适合 | 做法 |
|---|---|---|
| **保持独立（推荐）** | 大多数用户 | 两个插件各自安装、各自开关；task-flow 用 `neko` 图标与主题搭配 |
| 可选"Pro"打包 | 想要一键体验的用户 | 用 `bundle_into_theme.py` 对**主题的副本/分支**生成 "Astral Neko Prism Pro"，不动主仓库的纯主题版 |
| 直接并入主题仓库根 | 不推荐 | 破坏主题的纯数据定位，且无法单独关闭钩子 |

## 4. 想做得更深需要宿主支持（建议向 Antigravity 反馈）
1. 主题 schema 增加流程/任务相关语义色（如 `flowOk/flowFail/flowRunning`），并允许 `user_markdown` 引用主题语义色；
2. 钩子载荷提供当前主题 id/mode；
3. `PostToolUse` 提供结果大小/耗时，`Stop` 允许展示 `user_markdown`（目前最后一轮靠下一次模型调用前显示）。

## 5. 未验证项（诚实说明）
- `user_markdown` 在 App/CLI/IDE 中对表格、emoji 的实际渲染效果，我无法在沙箱里看到；
- 同插件内 `hooks.json` 与主题数据同时存在时，宿主的加载行为按文档应正常，但没有真机验证；
- 仓库里 `fast-thinking/`、`quota-guard/`、`context-diet/`、`task-flow/` 位于根主题插件目录之下，宿主是否会把它们当作嵌套插件自动发现，同样未验证。
