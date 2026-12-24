# Context Diet 插件设计文档

> 目标：让进入上下文的内容更少，并在上下文过大之前提示交接，从而降低"上下文与思考长度"。

## 1. 先说清边界

- 钩子拿不到 **token 数** 和 **工具返回内容**，插件也不能压缩、删除已有历史，更不能限制模型内部思考 token。
- 所以本插件做的是三件可行的事：**减少新进入的内容**、**监控增长并提示交接**、**用提示词抑制复述**。
- 上下文大小用 **transcript 文件大小** 估算（≈4 字节/token），只是粗略代理：宿主可能自行压缩/截断，且中文每字 3 字节会使估算偏高。文档与提示里都标注"估算"。

## 2. 与另外两个插件的分工

| 插件 | 管什么 |
|---|---|
| fast-thinking | 思考**多久**、要不要想（效率） |
| quota-guard | 重复/失败/轮询等**浪费调用**（次数） |
| **context-diet** | 进入上下文的**体量**（大小） |

三者规则文本互不重叠，可同时启用。

## 3. 机制

```mermaid
flowchart TD
  V[PreToolUse view_file] --> C{大文件且无范围?<br/>或范围过大?}
  C -->|是| O1["overwrite: StartLine/EndLine"]
  C -->|否| P1["{}"]
  R[PreToolUse run_command] --> S{简单命令且命中<br/>git log / pip install 且无限制?}
  S -->|是| O2["overwrite: CommandLine 加限制参数"]
  S -->|否| P2["{}"]
  I[PreInvocation] --> T{transcript 大小跨过新阈值?}
  T -->|是| M["注入一次提示；级别2/3 要求写 handoff.md"]
  T -->|否| N["{}"]
```

1. **读取收缩**（`view_file`）：无行范围且文件 >30KB → 只取前 250 行；只给 `StartLine` 同理；显式范围 >500 行 → 截到 500 行。图片/PDF 等二进制按扩展名跳过，文件不存在或参数类型异常则不干预。依据文档，参数被 `overwrite` 改写时宿主会在工具结果前加"参数被 hook 改写"的通知，模型因此知道需要分页继续读，不会误以为文件只有这些。
2. **命令收缩**：仅改写**简单命令**（含 `| ; & < > $ ( )` 等 shell 元字符一律不动，避免改变管道语义）。默认两条：无限制的 `git log` 加 `-n 50`；`pip install` 加 `-q`（错误仍会输出）。规则在 `config.json` 的 `command_rewrites`，可自行增删。
3. **增长监控**：默认 transcript 约 300/600/900KB 三级。每级只提醒一次；级别 2/3 要求模型把目标、进展、关键决策、下一步写进 `scratch/handoff.md` 并建议用户新开会话；级别 2/3 同时给用户一条可见的 `user_markdown` 提示。transcript 变小（压缩/新会话）时级别回落。
4. **抑制复述**：会话提示与规则要求思考和回复不复述已有内容、引用只取必要行。这是提示词级约束，效果依模型而定。

## 4. 关键设计决策

1. **改写而非拒绝**：拒绝会多花一轮调用（与 quota-guard 的目标冲突）；改写让同一次调用直接拿到更小的结果。
2. **保守改写**：只在"几乎肯定过量"时改（大文件无范围、无限制的 git log）。拿不准一律透传。
3. **透传输出 `{}`，改写输出 `{"overwrite": {...}}`，不输出 `decision: allow`**——`allow` 会自动批准调用并绕过用户权限确认。这里依赖的假设：不含 `decision` 的输出沿用宿主默认权限流程（与 quota-guard 一致，文档中 `decision` 标为可选）。
4. **失败放行**：异常输出 `{}` 并退出 0；`Stop` 永不阻止停止。
5. **无关工具快速路径**：不加锁、不读写状态。状态仅在变化时原子写盘。
6. **交接优先于压缩**：插件无法压缩历史，最有效的"降低上下文"手段是在合适时机带着摘要换新会话。

## 5. 模式

| 模式 | 大文件阈值 | 默认读取行数 | 显式范围上限 | 提醒级别（KB） |
|---|---|---|---|---|
| off | — | — | — | — |
| balanced（默认） | 30KB | 250 | 500 | 300/600/900 |
| aggressive | 15KB | 150 | 300 | 150/350/600 |

`CONTEXT_DIET_MODE` 环境变量可临时覆盖。

## 6. 指标

`Stop` 时追加 `$PLUGIN_DATA/metrics.jsonl`（1MB 单代轮转）：
`ts, conversationId, ctx_kb, level, clamped_reads, rewritten_cmds`。
评估方法：同批任务 `off` vs `balanced`，比较回合末 `ctx_kb`，同时抽查结果是否因分页读取而变差、调用次数是否明显增加。

## 7. 风险与限制

- **可能增加调用次数**：被截断的文件需要分页继续读。阈值过低时反而更耗额度，故默认较宽松，可调。
- **改写会覆盖模型的显式意图**（超大范围被截到上限），靠宿主的改写通知兜底。
- `view_file`、`run_command` 的参数名（`AbsolutePath`、`StartLine`、`EndLine`、`CommandLine`）取自当前工具定义；宿主改名后相应功能失效但不会出错。
- transcript 大小只是代理指标，见第 1 节。
- 多个插件同时改写同一调用时的合并顺序由宿主决定，未验证。

## 8. 后续方向

- 若 `PostToolUse` 将来提供结果大小，可对超大工具输出做 `overwriteResult` 摘要截断。
- 增加 `grep_search`/`list_dir` 的结果数量上限（需确认参数名）。
- 自动生成 `handoff.md` 的模板与校验。

## 9. 安装与测试

```bash
# 将 context-diet/ 放入 .agents/plugins/ 或 ~/.gemini/config/plugins/
python3 context-diet/tests/test_context_diet.py   # 16 个单测
```
