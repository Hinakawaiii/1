# Fast Thinking 插件设计文档

> 目标：缩短 Antigravity 中"从提问到拿到可用结果"的时间。

## 1. 先说清边界

插件（rules / skills / hooks / MCP）运行在 **模型之外**，不能改变模型解码速度、思考 token 预算或服务端推理配置。
因此本插件的"加速"指 **减少无效思考和多余往返**，而不是让同一段推理跑得更快。效果因模型与任务而异，设计中内置指标记录用于实测，**文档不承诺具体加速倍数**。

## 2. 延迟从哪来

| 来源 | 表现 | 本插件对策 |
|---|---|---|
| 过度推理 | 简单问题也做长篇方案对比 | 回合级难度分类 + 提示"直接作答" |
| 重复规划 | 每步前重新推演 | 规则：一次规划、按计划执行 |
| 串行工具调用 | 可并行的读/搜索逐个发起，每次多一轮模型调用 | 规则 + 会话级提示：独立调用并行 |
| 无限探索 | 工具循环 10+ 轮仍在发散 | `PreInvocation` 阈值收敛提示 |
| 输出冗长 | 复述问题、堆背景 | 规则：结论优先 |

## 3. 架构

```
fast-thinking/
├── plugin.json            清单
├── hooks.json             注册 SessionStart / PreInvocation / Stop
├── config.json            模式与阈值（每次调用读取，改完即生效）
├── rules/AGENTS.md        常驻规则（7 条）
├── skills/fast-thinking/  切换模式、读指标、诊断慢回合
├── scripts/fast_think.py  三个 hook 共用入口（仅标准库，失败放行）
└── tests/                 13 个单测
```

### 数据流

```mermaid
flowchart TD
  A[SessionStart] -->|一次性| B[注入 fast-mode 指令]
  C[PreInvocation n=0] --> D{classify lastUserInput}
  D -->|trivial| E[提示: 直接作答]
  D -->|action| F[提示: 简短规划后动手并行]
  D -->|complex / normal| G[不加限制]
  H[PreInvocation n>=阈值] --> I{本回合已提醒?}
  I -->|否| J[注入收敛提示并记录]
  I -->|是| K[无输出]
  L[Stop] --> M[写 metrics.jsonl 并清理状态, 永不阻止停止]
```

## 4. 关键设计决策

1. **质量优先，保守分类**：`classify` 只在把握较高时才判为 trivial/action；含架构、根因、安全、并发等关键词或长输入/代码块一律视为 complex，不加速提示。拿不准返回 normal（不干预）。
2. **复杂任务不被截断**：complex 回合只在最后一个阈值（默认 16 次调用）才提醒收敛。
3. **幂等与低开销**：`PreInvocation` 每次模型调用都会触发，所以：仅 `invocationNum==0` 做回合提示；收敛提示按阈值只发一次（状态存 `artifactDirectoryPath/scratch/.fast_think_state.json`）；每次最多注入一条；脚本无外部依赖，超时 5 秒。
4. **失败放行**：任何异常输出 `{}` 并退出 0；输出严格限定 `injectSteps`（宿主按严格 schema 解析）；`Stop` 钩子永不返回 `continue`。
5. **会话级提示只发一次**：`SessionStart` 的 `systemMessage` 会保留在轨迹中，无需每轮重复。
6. **可关闭、可调**：`config.json` 的 `mode`（`off`/`balanced`/`aggressive`），或环境变量 `FAST_THINKING_MODE` 覆盖。

## 5. 模式

| 模式 | 会话提示 | 回合提示 | 收敛阈值（模型调用次数） |
|---|---|---|---|
| off | 否 | 否 | — |
| balanced（默认） | 是 | 是 | 8, 16 |
| aggressive | 是 | 是 | 5, 10, 16 |

## 6. 指标与验证方法

`Stop` 时向 `$PLUGIN_DATA/metrics.jsonl`（缺省 `fast-thinking/.data/`）追加：
`ts, conversationId, invocations, nudges, complexity, seconds`。

A/B 评估建议：同一批任务分别用 `off` 与 `balanced` 各跑若干次，比较 `invocations` 与 `seconds` 的中位数，同时人工抽查结果正确性——**只有速度提升且正确性不降才算有效**。

## 7. 风险与限制

- 提示词类干预对不同模型影响不同，可能不明显，也可能让模型过早收敛；`off` 模式与关键词保护用于缓解。
- 关键词分类较粗糙，中英文之外语言基本落入 normal（不干预）。
- 钩子同步执行，位于每次模型调用的关键路径；脚本已保持毫秒级。
- 未使用 transcript 解析来检测"可并行却串行"的调用（transcript 格式未在文档中约定）。

## 8. 后续方向

- 解析 `transcriptPath` 检测连续的只读串行工具调用，针对性提示并行。
- 基于历史 metrics 自适应调整阈值。
- 用 `PostToolUse` 对超长工具输出给出截断/摘要建议，减少上下文膨胀带来的延迟。

## 9. 安装与测试

```bash
# 作为插件目录使用：将 fast-thinking/ 放入 .agents/plugins/ 或 ~/.gemini/config/plugins/
python3 fast-thinking/tests/test_fast_think.py
```

## 10. v0.2.0 优化记录

| 改动 | 原因 |
|---|---|
| 续接短语（"继续"、"ok"、"go on" 等）永不判为 trivial | 这类回复依赖上文，若误判会让模型在任务中途被提示"直接作答" |
| ASCII 关键词改为词边界匹配（CJK 仍为子串） | 避免 `add`↔`address`、`run`↔`prune`、`design`↔`designer` 的误判 |
| 状态仅在内容变化时写盘，且使用原子替换（tmp + `os.replace`） | 减少每次模型调用的 I/O，避免写到一半被读到半截 JSON |
| 开启指标时不走 PreInvocation 快速路径 | 否则低于首个阈值的调用不会被计数，`invocations` 指标会偏低（有回归测试） |
| `metrics.jsonl` 超过 1MB 单代轮转 | 防止无限增长 |
| 钩子命令改为 `python3 … \|\| python …` | Windows 常无 `python3`（Store 占位程序会失败），回退到 `python` |
| 缩短会话/回合提示和规则文本；去掉与 quota-guard 重叠的"不重复读取" | 这些文本本身占用上下文额度；两个插件同时启用时职责互不重叠 |

实测（本机 VM）：单次钩子 ≈ 160ms，其中解释器启动 ≈ 145ms，脚本自身 ≈ 15ms；瓶颈在 Python 启动而非逻辑，因此未做更激进的微优化。
