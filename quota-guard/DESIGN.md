# Quota Guard 插件设计文档

> 目标：减少 Antigravity 中"花了额度但没产出价值"的调用。

## 1. 先说清边界

- 钩子拿不到 **token 用量**，`PostToolUse` 也拿不到 **工具返回内容**，所以本插件只能按"调用次数/调用模式"来节省，**不是精确的额度计量器**。
- 它不能读取或修改账户额度，也无法限制模型自身的思考长度（这一点见同仓库的 `fast-thinking`）。
- 因此设计原则是：只拦截 **几乎可以确定是浪费** 的调用；拿不准的情况交给用户确认或只给提示，绝不为省额度牺牲正确性。

## 2. 额度浪费从哪来 → 对策

| 浪费模式 | 检测方式 | 动作 |
|---|---|---|
| 同一文件/搜索反复读取 | `PreToolUse`：同名同参数只读调用，期间无修改，超过 `1+max_repeats` 次 | **deny** + 说明 |
| 同一失败命令原样反复重试 | `PostToolUse` 记失败；同命令失败 ≥2 次且期间无编辑/环境变更 | **deny** + 说明 |
| 反复查询后台任务状态 | `manage_task` 的 `status/list` 每回合 >3 次 | **deny**（系统会主动通知完成） |
| 子代理/图片生成失控 | 会话内按工具计数，超预算 | **ask**（不直接拒绝） |
| 回合过长、发散 | `PreInvocation`：第 40 次调用提醒收口；strict 模式 80 次终止 | 提示 / 可选终止 |
| 输出灌满上下文、整文件反复读 | 无法在钩子中检测输出大小 | 仅通过 `rules/AGENTS.md` 约束 |

## 3. 架构

```
quota-guard/
├── plugin.json
├── hooks.json                SessionStart / PreInvocation / PreToolUse(*) / PostToolUse(run_command) / Stop
├── config.json               模式、去重工具表、预算、阈值（每次调用重新读取）
├── rules/AGENTS.md           常驻节省额度规则（7 条）
├── skills/quota-guard/       配置、报告、解释拦截
├── scripts/quota_guard.py    单一入口，按 hookEventName 分发，仅标准库
└── tests/                    23 个单测
```

```mermaid
flowchart TD
  T[PreToolUse] --> D{只读且已读过<br/>且期间无修改?}
  D -->|超限| X1[deny: 重复读取]
  D -->|否| P{manage_task 轮询超限?}
  P -->|是| X2[deny: 轮询]
  P -->|否| R{run_command 同命令<br/>已失败≥2次且无变更?}
  R -->|是| X3[deny: 重试失败]
  R -->|否| B{超出预算?}
  B -->|是| X4[ask 用户]
  B -->|否| OK["{} 透传并更新 epoch"]
```

### 状态模型

按 `conversationId` 存于 `artifactDirectoryPath/scratch/.quota_guard_state.json`，`fcntl` 加锁（并行工具调用会并发触发钩子）。
- ~~`fepoch`~~（v0.1）：已在 v0.2 由"按路径失效"取代，见第 10 节。
- `eepoch`：仅编辑工具或命中安装/构建类模式的命令后 +1，用于判断"失败命令是否有机会已被修复"。
- 回合状态在 `invocationNum==0` 时重置（用户可能在回合之间改过文件）；预算与统计按会话累计，统计在 `Stop` 落盘后清零。

## 4. 关键设计决策

1. **透传输出 `{}`，绝不输出 `decision: allow`**：`allow` 会自动批准工具调用，绕过用户原有的权限确认。这是本插件最容易写错的安全点，有专门单测。
2. **预算超限用 `ask` 而不是 `deny`**：子代理/图片是否值得，只有用户知道。
3. **允许一次重复**（`max_repeats: 1`）：上下文可能被截断，第二次读取常有合理性；第三次才拦截。
4. **web 类去重不受编辑影响**，文件类受 `fepoch` 影响。
5. **失败放行**：任何异常输出 `{}` 并退出 0；`Stop` 永不阻止停止；严格 schema 下只用文档规定的字段。
6. **硬终止默认关闭**：只有 `strict` 模式启用 `hard_invocations`，避免误伤合法的长任务。
7. **规避拦截不被鼓励**：规则要求模型遇到拦截时按 reason 调整，而不是微调参数绕过。

## 5. 模式

| 模式 | 去重/重试/轮询/预算 | 提醒收口 | 硬终止 |
|---|---|---|---|
| off | 关 | — | — |
| balanced（默认） | 开 | 第 40 次调用 | 关 |
| strict | 开 | 第 25 次 | 第 80 次 |

`QUOTA_GUARD_MODE` 环境变量可临时覆盖。

## 6. 指标

`Stop` 时追加到 `$PLUGIN_DATA/metrics.jsonl`：
`ts, conversationId, invocations, blocked_dup, blocked_retry, blocked_poll, asked_budget`。
每次被拦截的调用大致相当于省下一轮模型调用及其上下文，可据此估算收益。

## 7. 风险与限制

- 工具名称（`view_file`、`grep_search` 等）依赖宿主实际命名；表在 `config.json` 中，名称不符时仅会失效，不会误拦。
- 误拦风险：例如文件被外部程序在回合中修改；可调大 `max_repeats` 或切到 `off`。
- `run_command` 视为会修改文件，所以每次命令后文件去重都会重置，偏保守（少拦、不误拦）。
- 预算计数不区分子代理是否真的昂贵。

## 8. 后续方向

- 若宿主未来向 `PostToolUse` 提供结果大小，则可加"超大输出"提示/截断（`overwriteResult`）。
- 解析 transcript 估算上下文规模，在接近上限前建议开新会话。
- 基于 metrics 自动调整阈值。

## 9. 安装与测试

```bash
# 将 quota-guard/ 放入 .agents/plugins/ 或 ~/.gemini/config/plugins/
python3 quota-guard/tests/test_quota_guard.py
```

## 10. v0.2.0 优化记录

| 改动 | 原因 |
|---|---|
| **修复：调用签名忽略展示类参数**（`toolAction`、`toolSummary`、`waitForPreviousTools`、`Description` 等，见 `ignore_args`） | v0.1 把这些字段算进签名，而它们每次调用都不同，真实场景下去重和失败重试保护几乎不会命中 |
| 命令行空白折叠后再比较 | `pytest  -x` 与 `pytest -x` 视为同一命令 |
| 文件类去重改为**按路径失效**：编辑 `/src/a.py` 只清除与该路径相关的读取（同文件、其上层目录搜索、其下层路径）；`run_command` 仍清除全部 | v0.1 任意修改会使所有去重失效，漏掉了本该拦截的重复读取 |
| 子代理预算按 `Subagents` 数组长度计数（`budget_units`） | 一次调用可启动多个子代理，v0.1 只按调用次数计 |
| 不相关工具走快速路径：不加锁、不读写状态 | `PreToolUse` 匹配所有工具，大多数调用与本插件无关 |
| 状态仅在变化时原子写盘；指标 1MB 轮转 | 减少 I/O、防止无限增长 |
| 钩子命令改为 `python3 … \|\| python …` | Windows 兼容 |
| 缩短提示与规则文本 | 注入文本本身消耗额度 |

已知局限：路径失效只认 `path_keys` 中配置的参数名；宿主若使用其他参数名，会退化为保守行为（视为路径未知，任何编辑都会使其失效），不会造成误拦。
