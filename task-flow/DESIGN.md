# Task Flow 插件设计文档

> 目标：让用户在 agent 工作过程中，清楚看到"现在做到哪一步、做了什么、哪里失败、花了多久"。

## 1. 先说清边界

- 钩子能看到：工具名、参数、是否出错及错误文本、调用时机。**看不到**：工具返回内容、模型思考内容、token 数。
- 因此显示的是**调用流程**（做了什么），不是**推理过程**，也不展示工具输出。
- 耗时：默认只有每轮耗时（两次 `PreInvocation` 之间，含模型推理 + 工具执行）；需要逐调用耗时要启用 `hooks.full.json`（多一个 `PreToolUse` 钩子）。

## 2. 显示效果

```
▸ 第 1 轮 · 本轮 0.7s · 累计 2 次调用（❌1） · 总用时 0.7s
> 当前：修复登录 bug

|   | 工具        | 对象              | 耗时 / 错误      |
|---|-------------|-------------------|------------------|
| ❌ ⚡ | run_command | `pytest -x`       | exit status 1    |
| ✅ 📖 | view_file   | `/src/app.py:1-80`|                  |

计划　✅ 读代码 → ▶️ 修复 → ⬜ 验证
```
（上面是实际脚本输出，见第 6 节测试）

三档：`compact`（一行摘要）、`detailed`（默认，最多 8 行表格）、`verbose`（最多 20 行 + 新回合开头回顾上一回合）；`off` 关闭。

## 3. 机制

| 事件 | 作用 |
|---|---|
| `PostToolUse`（`*`） | 记录调用（工具、对象、成败、错误）；捕获 `update_steps` 的计划清单与 `update_focus` 的当前焦点 |
| `PreToolUse`（仅 full） | 记录开始时间 → 逐调用耗时 |
| `PreInvocation` | `n==0` 重置回合；`n>0` 渲染**上一轮**的调用 + 计划 + 累计 |
| `Stop` | 把本回合完整时间线追加到 `scratch/task_flow.md`（>200KB 轮转） |

渲染通过 `injectSteps` 的 `systemMessage`：模型可见文本为空串，内容放在 `metadata.user_markdown`。按文档，这样 UI 内联渲染 markdown，**模型只收到空文本**，所以不占上下文。（"空文本是否会在轨迹里留下极小的步骤记录"取决于宿主，未验证。）

## 4. 关键设计决策

1. **默认 lite 钩子**：每个钩子都是一次进程启动（本机实测约 150ms）。`PreToolUse + PostToolUse` 会让每次工具调用多 ≈300ms。默认只挂 `PostToolUse`，把逐调用耗时留作可选。
2. **显示滞后一轮**：`PostToolUse` 不能注入消息，只有 `PreInvocation` 能；所以一轮的调用在下一次模型调用前显示。最后一轮也会显示（最终回答的那次模型调用前触发）。
3. **隐藏噪声工具**：`update_steps`/`update_focus` 不进表格，但其内容用于计划行和"当前"行。
4. **脱敏**：命令/路径按 `redact_patterns` 脱敏（Bearer、`token=`、`ghp_`、`sk-`、`AKIA`…），截断到 60 字符，去掉换行、`|`、反引号以免破坏表格。时间线文件同样脱敏。
5. **不加规则文本**：不注入任何给模型的指令，零额外上下文。
6. **失败放行**：异常输出 `{}`；`Stop` 永不阻止停止；状态仅变化时原子写盘，`fcntl` 加锁（并行工具调用会并发触发 `PostToolUse`）。
7. **图标可换**：`default`（emoji）、`neko`（与 Astral Neko Prism 气质一致）、`ascii`（无字体依赖）。

## 5. 风险与限制

- 并行钩子进程增加每次工具调用的延迟（与 fast-thinking 的目标有张力），故默认 lite。
- 工具名（`run_command`、`view_file` 等）与参数名取自当前工具定义；变更后对象列会退化为"第一个字符串参数"。
- `user_markdown` 的渲染能力（表格、emoji）依赖宿主；`ascii` 图标 + `compact` 是最保守的组合。
- 钩子无法区分"子代理内部"的调用与主代理调用（取决于宿主是否触发钩子）。

## 6. 测试

```bash
python3 task-flow/tests/test_task_flow.py   # 18 个：渲染、脱敏、计划、轮次、时间线、集成脚本
```
测试过程中发现并修复了一个真实缺陷：`Authorization: Bearer <token>` 会被"`authorization=`"规则先吞掉 `Bearer` 一词而漏掉令牌本体；现已调整规则顺序并让该规则吸收认证方案词，且有回归测试。

## 7. 与主题皮肤的关系

见 [THEME_INTEGRATION.md](./THEME_INTEGRATION.md)。
