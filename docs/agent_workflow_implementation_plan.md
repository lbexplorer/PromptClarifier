# PromptClarifier Agent Workflow Implementation Plan

> 用途：作为后续开发的阶段性执行指引。本文只描述每个阶段的目标、任务和验收标准，避免一次性重构过大。

## 总原则

- 直接采用 LangGraph / Graph Workflow 架构，但按阶段迁移功能。
- 每个阶段只完成一个明确目标，保持 `/api/optimize` 响应结构兼容。
- 优先复用现有 `llm_client`、`mode_detector`、`prompt_optimizer`、`prompt_evaluation` 和前端组件。
- 默认优化链路保持轻量，不把多次 LLM 调用、Judge 或自动迭代作为默认行为。
- 每阶段完成后运行后端测试、前端测试或构建，并更新开发记录。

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

- 能识别用户原始需求中的硬约束、输出要求和关键动作。
- 模型解析失败时仍能返回可用结果。
- `parsed_requirement` 不破坏现有 API 兼容性。
- 覆盖典型约束保留测试。

---

## Phase 3：SelfCheck 与本地质量检查

**目标**

在生成结果后进行轻量本地检查，优先发现硬约束、输出要求和关键动作遗漏。

**任务**

- 新增 `self_check_node`。
- 检查 `constraints`、`required_actions`、`outputs` 是否在 `optimized_prompt` 中覆盖。
- 将严重遗漏写入 `warnings` 和 `self_check`。
- 默认不调用 LLM。
- 为后续 Refiner 保留明确的问题列表。

**验收标准**

- 原始需求中的明确硬约束遗漏时能被标记。
- 默认优化速度无明显下降。
- SelfCheck 结果可用于 debug 或后续修复链路。

---

## Phase 4：Human-in-the-loop

**目标**

当需求缺少核心输入时，Graph 能暂停并请求用户补充，而不是盲目生成。

**任务**

- 在 `parse_requirement_node` 后增加条件判断。
- 定义 `waiting_user` 状态响应。
- 新增或扩展 resume 接口，用于用户补充后继续执行。
- 前端新增轻量确认卡片，展示问题并提交补充信息。
- 保存必要的 `run_id` 和中间状态。

**验收标准**

- 缺少正文、目标格式、输入材料等核心信息时返回待补充状态。
- 用户补充后可继续原流程。
- 普通完整需求不进入等待状态。

---

## Phase 5：迭代优化 Refiner

**目标**

基于 SelfCheck 或评估结果，对提示词进行定向修复，形成 V1 到 V2 的优化闭环。

**任务**

- 新增 `refine_prompt_node`。
- 根据 `self_check` 或 `evaluation` 的问题生成修复指令。
- 设置停止条件：
  - 分数达到阈值。
  - 关键约束无遗漏。
  - 达到最大迭代次数。
  - 分数提升低于阈值。
- 自动迭代默认关闭，仅在质量优先模式或手动触发时启用。
- 保存 V1 / V2 版本记录。

**验收标准**

- Refiner 是定向修复，不是无约束重写。
- 不出现无限循环。
- 普通优化请求不会默认变慢。
- 历史记录能区分不同版本。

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
- 新增 Graph debug 接口或扩展现有 DebugPanel 数据源。
- 前端 DebugPanel 展示 Graph 执行路径和节点结果。
- 后续可选接入 LangSmith。

**验收标准**

- 能定位问题出在 Parser、Generator、SelfCheck、Evaluator 或 Refiner。
- 能看到每个节点耗时。
- Debug 功能不影响普通优化响应。

---

## 推荐执行顺序

1. 先执行 Phase 0 和 Phase 1，完成 Graph 架构切换。
2. 再执行 Phase 2，提升结构化需求理解能力。
3. 之后执行 Phase 3，用本地规则检查约束遗漏。
4. Human-in-the-loop、Refiner 和 Trace 分别作为独立阶段推进。

下一张开发任务建议：

```text
实现 Phase 1：OptimizationGraph Skeleton。
新增 LangGraph 依赖和 backend/app/graphs/optimization_graph.py，
将现有 /api/optimize 内部流程迁移到 Graph 调度，
但保持 OptimizeRequest/OptimizeResponse 完全兼容。
不新增 Parser、SelfCheck、Refiner，不改前端 UI。
完成后运行后端测试和前端构建，并更新 README 与 docs/开发记录.md。
```
