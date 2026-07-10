# PromptClarifier Agent Workflow Implementation Plan

> 用途：作为后续开发的阶段性执行指引。本文只描述每个阶段的目标、任务和验收标准，避免一次性重构过大。

## 总原则

- 直接采用 LangGraph / Graph Workflow 架构，但按阶段迁移功能。
- 每个阶段只完成一个明确目标，保持 `/api/optimize` 响应结构兼容。
- 优先复用现有 `llm_client`、`mode_detector`、`prompt_optimizer`、`prompt_evaluation` 和前端组件。
- 默认优化链路保持轻量，不把多次 LLM 调用、Judge 或自动迭代作为默认行为。
- LLM 输出控制作为通用能力放在 `llm_client` 层：外层接口保持 JSON，`optimized_prompt` 内部可按 mode 使用 Markdown / 结构化文本，所有链路共用解析、归一化和格式错误处理。
- 每阶段完成后运行后端测试、前端测试或构建，并更新开发记录。

---

## 目标工作流总览

PromptClarifier 引入 LangGraph 后采用双链路设计：默认快速链路负责稳定、快速地产生优化结果；迭代优化链路只在用户主动分析、追求更高质量或规则判断需要修复时触发。

### Lane 1：快速链路 Fast Path

默认 `/api/optimize` 只走快速链路：

```text
用户输入原始需求
    ↓
Graph State 初始化
    ↓
Mode Router Node
    ↓
Requirement Parser Node
    ↓
Prompt Generator Node
    ↓
Self-Check Node
    ↓
Finalize / 结果输出
```

节点职责：

- `Graph State 初始化`：写入 `raw_prompt`、`mode`、`quality_mode`、`iteration`、`trace` 等运行时字段。
- `Mode Router Node`：识别 `auto / basic / professional / planning`，写入 `resolved_mode`。
- `Requirement Parser Node`：基于 LLM + fallback 抽取 `intent`、`constraints`、`required_actions`、`outputs`、`missing_info` 等结构化字段。
- `Prompt Generator Node`：基于 `parsed_requirement` 与 mode 模板生成 `optimized_prompt` 和 `clarification`。
- `Self-Check Node`：本地规则校验约束、动作、输出和关键字段是否遗漏。
- `Finalize Node`：输出优化后 Prompt、Clarification、状态和必要的调试信息。

快速链路设计约束：

- 默认响应更快。
- 不是所有节点都调用 LLM。
- 规则节点本地执行，优先保证可控和低成本。
- `Self-Check` 只做轻量检测，不在默认链路中自动多轮重写。

### Lane 2：迭代优化链路 Iterative Path

迭代优化链路按需触发，不作为普通优化的默认路径：

```text
Prompt Evaluator Node
    ↓
Need Refine?
    ├─ No → Finalize / 最终版本输出
    └─ Yes
         ↓
      Prompt Refiner Node
         ↓
      Re-evaluate / 回到评估节点
         ↓
      达标后 Finalize / 新版本输出
```

节点职责：

- `Prompt Evaluator Node`：复用规则评估、Embedding Semantic、LLM Judge 和 Final Score 体系。
- `Need Refine?`：基于分数、遗漏约束、风险等级和迭代次数判断是否需要修复。
- `Prompt Refiner Node`：根据评估问题定向修复上一版 Prompt。
- `Re-evaluate Node`：重新评估新版本，更新评分和问题清单。
- `Human-in-the-loop / Interrupt`：在迭代链路稳定后作为增强节点引入，当修复方向不确定、缺少外部材料或多轮效果不佳时，允许用户确认方向、补充信息或选择修复策略。
- `Finalize Node`：输出优化后 Prompt、Clarification 和新版本。

迭代链路设计约束：

- 默认不自动进入迭代链路。
- Refiner 和 LLM Judge 必须可选，避免拖慢普通优化。
- 每次迭代必须有停止条件，避免无限循环。
- 版本历史需要区分 V1 / V2 / 最终版本。

### 节点类型约定

- 蓝色节点：规则 / 路由节点，默认本地执行。
- 紫色节点：LLM 节点，可能调用模型，应控制调用次数。
- 绿色节点：Human-in-the-loop 节点，需要用户确认或补充。
- 虚线流程：可选流程或反馈回路，不进入默认普通优化链路。

---

## Phase 0：接入边界确认

**目标**

确认 LangGraph 接入方式、依赖范围和兼容边界，为后续迁移降低风险。

**任务**

- 确认是否新增 `langgraph` 到 `backend/requirements.txt`。
- 明确 Graph 只负责流程编排，不重写现有生成、检测和评估逻辑。
- 明确 Phase 1 不新增 Parser、SelfCheck、Human-in-the-loop 或 Refiner。
- 明确 `OptimizeRequest` 和 `OptimizeResponse` 在 Phase 1 保持不变。

**验收标准**

- 后续开发任务有清晰边界。
- 不改变现有用户可见功能。

---

## Phase 1：LangGraph Skeleton

**目标**

将现有 `/api/optimize` 主流程迁移到 `OptimizationGraph` 调度，但保持行为基本不变。

**任务**

- 新增 `backend/app/graphs/optimization_graph.py`。
- 定义最小 `OptimizationState`。
- 实现三个节点：
  - `detect_mode_node`：复用 `ManualModeDetector`。
  - `generate_prompt_node`：复用 `generate_llm_result`。
  - `finalize_node`：组装现有 `OptimizeResponse`。
- 保留 `optimize_prompt(request)` 作为 API 层调用入口，内部改为调用 Graph。
- 为 Graph 主流程补充最小单元测试。

**验收标准**

- `/api/optimize` 请求和响应结构保持兼容。
- `basic`、`professional`、`planning` 和 `auto` 模式仍可用。
- 默认不返回评估结果，`evaluation` 仍为 `None`。
- 后端测试通过，前端构建通过。

---

## Phase 2：Requirement Parser Agent

**目标**

在生成提示词前，将用户原始需求解析为结构化需求，减少关键约束遗漏。

**任务**

- 新增 `parse_requirement_node`。
- 定义 `ParsedRequirement` 数据结构，建议包含：
  - `intent`
  - `task_type`
  - `constraints`
  - `required_actions`
  - `outputs`
  - `missing_info`
- 优先支持 LLM 结构化解析。
- 提供 deterministic fallback，避免模型失败导致流程中断。
- 让 `generate_prompt_node` 可以读取 `parsed_requirement`。
- 在 debug 信息中暴露解析结果，便于检查。

**验收标准**

- 已完成：能识别用户原始需求中的硬约束、输出要求和关键动作。
- 已完成：模型解析失败或 Mock 模式下仍能通过 deterministic fallback 返回可用结果。
- 已完成：`parsed_requirement` 写入 Graph state，不破坏现有 API 兼容性。
- 已完成：覆盖路径、术语、章节位置、验证约束和原文句子的保留测试。

---

## Phase 3：SelfCheck 与本地质量检查

**目标**

在快速链路中加入本地 Self-Check，在生成结果后检查硬约束、输出要求和关键动作是否遗漏。

**任务**

- 新增 `self_check_node`。
- 基于当前 `ParsedRequirement` 主字段检查 `key_facts`、`actions`、`constraints`、`outputs` 中的高价值信息是否在 `optimized_prompt` 中覆盖。
- 优先检查 `preserve=exact` 或 `importance=high` 的槽位。
- 将遗漏项写入 `warnings` 和 `self_check`。
- 默认不调用 LLM。
- 不在默认链路中自动重写，只为后续 Evaluator / Refiner 保留明确问题列表。

**验收标准**

- 已完成：原始需求中的明确高价值字段遗漏时能被标记。
- 已完成：SelfCheck 仅本地执行，不调用 LLM，不自动重写优化结果。
- 已完成：`self_check_node` 已进入快速链路，流程变为 `detect_mode -> parse_requirement -> generate_prompt -> self_check -> finalize`。
- 已完成：`/api/debug/messages` 返回 `self_check` 预览；默认 `/api/optimize` 响应结构保持不变。

---

## Phase 4：迭代优化链路

**目标**

实现从 V1 到 V2 的迭代优化闭环：基于原始提示词、结构化需求、SelfCheck 和分析结果，对上一版优化提示词进行定向修复。

**任务**

- 新增迭代优化入口，用于用户主动触发“继续优化”。
- 构建 `iteration_context`，至少包含：
  - `raw_prompt`
  - `parsed_requirement`
  - `previous_optimized_prompt`
  - `self_check`
  - `evaluation`
  - `user_feedback`
  - `mode`
  - `task_type`
  - `version`
- 复用已有分析模块：如果用户已生成 `evaluation`，迭代链路直接使用；如果没有，则按需调用 `evaluate_prompt()`。
- 新增 `prompt_evaluator_node` 或迭代准备逻辑，复用现有规则评估、Embedding Semantic、LLM Judge 和 Final Score。
- 新增 `need_refine` 条件判断，基于 `self_check`、`evaluation`、用户反馈和版本次数判断是否需要修复。
- 新增 `refine_prompt_node`，根据问题清单生成修复指令并调用模型生成 V2。
- 引入多候选生成策略，默认生成 3 个候选：
  - `constraint_recovery`：优先恢复路径、术语、原句、硬约束和遗漏项。
  - `structure_actionability`：优先提升结构、步骤清晰度和可执行性。
  - `concise_integrated`：在不丢关键事实的前提下提升简洁度和整体表达。
- 新增 `re_evaluate_node`，对 V2 重新运行 SelfCheck 和 Evaluation。
- 新增 `quality_gate`，对每个候选执行质量门控：
  - 硬约束不退化。
  - 分数至少达到最小提升阈值。
  - 语义风险不升高。
  - 拒绝原因必须可解释。
- 从通过门控的候选中选择最佳版本；如果全部候选被拒绝，则保留上一版本并返回拒绝原因。
- 已完成：候选生成出现非标准 JSON、字段别名或缺失字段时，使用通用输出控制层解析/归一化；单个候选格式失败不会拖垮整轮迭代。
- 已完成：`IterationCandidate` 返回 `status` 和 `error`，前端可展示 `generation_failed`，所有候选格式失败时保留上一版本并返回可解释原因。
- 保存 V1 / V2 版本记录，确保历史记录能区分不同版本。
- 设置停止条件：
  - 分数达到阈值。
  - 关键约束无遗漏。
  - 达到最大迭代次数：最多迭代 3 轮，即允许 V1 -> V2、V2 -> V3、V3 -> V4，V4 后停止继续生成，避免无限循环。
  - 分数提升低于阈值。
- 自动迭代默认关闭，仅在用户主动继续优化、质量优先模式或用户主动分析后触发。

**验收标准**

- 能基于 V1 生成 V2，且 V2 是定向修复，不是无约束重写。
- 已完成：迭代链路支持 1-3 个候选，默认 3 个候选，并通过 Quality Gate 选择最佳可接受版本。
- 已完成：候选不满足硬约束、分数提升、风险控制要求时不会覆盖上一版本。
- 迭代优化必须使用 `raw_prompt` 和 `parsed_requirement` 作为质量锚点，避免沿着 V1 的错误继续偏移。
- 已有 `evaluation` 能作为迭代上下文复用；没有 `evaluation` 时可按需调用分析模块。
- V2 生成后会重新运行 SelfCheck 和 Evaluation。
- 不出现无限循环。
- 普通 `/api/optimize` 请求不会默认变慢。
- 历史记录能区分不同版本。

---

## Phase 5：Human-in-the-loop

**目标**

在已完成的迭代优化链路中引入轻量 Human-in-the-loop，使用户能在生成候选前确认方向、补充信息或选择修复策略，从而提升 V2 / V3 的质量。

**任务**

- 已完成：在候选生成前增加 Human Guidance 决策层，流程为 `build iteration_context -> guidance_required? -> generate candidates -> quality_gate`。
- 已完成：扩展 `/api/iterate`，支持 `guidance_answer`；首次需要用户参与时返回 `status="guidance_required"`，不生成候选。
- 已完成：新增规则型 `human_guidance` 服务，基于 SelfCheck、Evaluation、Quality Gate 拒绝原因和用户反馈生成 2-3 个推荐选项。
- 已完成：采用“选项驱动 + 少量补充问题”模式，每个选项包含 `id / label / description / source / priority / recommended`。
- 已完成：用户提交 guidance 后，将选择项和自由补充合并进本轮 refinement instruction，再进入 Phase 4 的多候选生成和 Quality Gate。
- 已完成：第一版不新增服务端 run store；前端保存待继续请求，并携带 `guidance_answer` 重新提交 `/api/iterate`。
- 已完成：前端新增 Human Guidance 卡片，展示推荐方向、来源和自由输入框。
- 已完成：前端新增迭代进度面板，展示 `构建上下文 -> 用户引导 -> 生成候选 -> 质量评估 -> 选择版本`。
- 已完成：快速优化仍走 `/api/optimize`，迭代优化走 `/api/iterate`，普通快速链路不受 HITL 影响。
- 用户已生成的分析结果作为 HITL 和迭代优化上下文复用；没有分析结果时，迭代链路可按需调用分析模块。

**验收标准**

- 已完成：无明确用户反馈且存在多个低分维度或 SelfCheck 遗漏时返回待确认状态。
- 已完成：修复方向存在多种合理选择时，系统能提出明确、少量、可回答的推荐选项。
- 已完成：用户补充后可继续原迭代流程，并进入多候选 + Quality Gate。
- 已完成：用户已提供明确反馈时不触发 guidance，直接进入候选生成。
- 已完成：默认快速链路不因可选 HITL 能力变慢。
- 已完成：HITL 不重新实现分析逻辑，而是复用 `self_check`、`evaluation`、`quality_gate` 和用户反馈。

---

## Phase 6：Trace 与可观测性

**目标**

让每次优化过程可解释、可调试、可展示。

**任务**

- 每个节点写入 trace：
  - node name
  - input summary
  - output summary
  - latency
  - warnings
  - model used
- trace 需要区分 Fast Path、Iterative Path、Human-in-the-loop 和反馈回路。
- 快速优化默认使用 `/api/optimize` 完整响应，不使用 token 级流式输出，避免截断和分段日志带来的不稳定体验。
- LangSmith 已接入摘要化 trace：顶层优化、关键 LangGraph 节点和迭代优化只记录输入/输出摘要、节点耗时、自检数量、候选状态和质量门控结论。
- 新增 Graph debug 接口或扩展现有 DebugPanel 数据源时，应复用摘要策略，避免默认展示完整原始提示词、候选全文或密钥类配置。
- 前端 DebugPanel 展示 Graph 执行路径和节点结果。

**验收标准**

- 能定位问题出在 Parser、Generator、SelfCheck、Evaluator 或 Refiner。
- 能看到每个节点耗时。
- Debug 功能不影响普通优化响应。

---

## 推荐执行顺序

1. 先执行 Phase 0 和 Phase 1，完成 Graph 架构切换。
2. 再执行 Phase 2，提升结构化需求理解能力。
3. 之后执行 Phase 3，用本地规则检查约束遗漏。
4. 再执行 Phase 4，实现 Evaluator → Refiner → Re-evaluate 的迭代优化链路。
5. 执行 Phase 5，为迭代链路补充 Human-in-the-loop / Interrupt。
6. 执行 Phase 6，补全 Trace 与可观测性。

下一张开发任务建议：

```text
实现 Phase 4：迭代优化链路。
新增用户主动触发的继续优化入口，
基于 raw_prompt、parsed_requirement、self_check、evaluation 和用户反馈构建 iteration_context，
生成定向修复指令并产出 V2，
复用已有分析结果或按需调用 evaluate_prompt()，
暂不实现 Human-in-the-loop。
完成后运行后端测试和前端构建。
```
