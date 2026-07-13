# PromptClarifier Agent Workflow Optimization Plan

> 用途：本文件作为 PromptClarifier 下一阶段 Agent 工作流重构的项目指引，供 Codex 在后续开发任务中参考。  
> 核心目标：将项目从“模板驱动的提示词优化工具”升级为“基于 LangGraph 的多阶段 Agent 工作流系统”。

---

## 1. 总体决策

下一阶段直接采用 **LangGraph / Graph Workflow 架构**，不再先手写简化版 Coordinator 后迁移。

原因：

- 项目目标不仅是实现功能，也是学习大模型应用开发与 Agent 开发。
- 后续功能包含需求解析、提示词生成、质量评估、人工确认、迭代优化，天然适合 Graph 编排。
- Graph 架构可以减少后期重复迁移成本，并提升项目的技术展示价值。

执行原则：

```text
架构直接上 Graph，功能分阶段迁移。
```

不要一次性重构全部功能；先用 LangGraph 包住现有主流程，再逐步加入 Parser、SelfCheck、Human-in-the-loop 和 Refiner。

新的项目定位：

```text
PromptClarifier 是一个面向 AI 使用场景的多阶段 Agent 工作流系统，
用于将用户模糊、混乱、不完整的原始需求解析为结构化需求，
再生成可执行的优化后 Prompt，并通过质量评估、交互式澄清和迭代优化持续提升结果质量。
```

该阶段的重点不仅是功能可用，也要服务于“大模型应用开发 / Agent 开发实践项目”的学习目标。因此后续开发应适当引入 LangGraph、结构化输出、Human-in-the-loop、Agent trace 等技术点，使项目具备技术展示价值。
---

## 2. 目标架构

目标流程：

```text
/api/optimize
    ↓
OptimizationGraph
    ↓
detect_mode
    ↓
parse_requirement
    ↓
need_clarification?
    ├─ yes → interrupt / waiting_user → resume
    └─ no
         ↓
generate_prompt
    ↓
self_check
    ↓
evaluate_prompt
    ↓
need_refine?
    ├─ yes → refine_prompt → evaluate_prompt
    └─ no
         ↓
finalize
```

第一版不需要完整实现所有节点，优先搭建最小 Graph Skeleton。

---

## 3. Agent / Node 分工

| Node / Agent | 职责 | 是否默认调用大模型 |
|---|---|---|
| `detect_mode_node` | 复用现有 mode 解析逻辑，得到 `basic / professional / planning` | 否 |
| `parse_requirement_node` | 将原始需求解析为结构化字段 | 可选，第一版可 LLM + fallback |
| `generate_prompt_node` | 基于 mode template 和 parsed requirement 生成优化后提示词 | 是 |
| `self_check_node` | 检查约束、关键词、输出要求是否遗漏 | 否 |
| `evaluate_prompt_node` | 复用现有规则 / 语义 / Judge 评估体系 | 默认本地规则，Judge 可选 |
| `refine_prompt_node` | 根据评估问题进行定向修复，生成新版本 | 仅质量优先模式调用 |
| `finalize_node` | 整理最终响应、trace、history payload | 否 |

---

## 4. Graph State 设计

建议定义统一状态对象，例如：

```python
class OptimizationState(TypedDict, total=False):
    run_id: str
    raw_prompt: str
    mode: str
    resolved_mode: str
    task_type: str

    parsed_requirement: dict
    optimized_prompt: str
    clarification: dict

    self_check: dict
    evaluation: dict
    repair_result: dict

    quality_mode: str
    iteration: int
    max_iterations: int

    status: str
    warnings: list[str]
    trace: list[dict]
```

要求：

- 每个 node 只更新自己负责的字段。
- 每个 node 需要写入简短 trace，便于 DebugPanel 展示。
- 不要在多个 node 中重复解析同一字段。

---

## 5. 分阶段实施路线

### Phase 1：LangGraph Skeleton

目标：让 `/api/optimize` 内部改为调用 `OptimizationGraph`，但功能行为尽量保持不变。

实现内容：

- 新增 `backend/app/graphs/optimization_graph.py`
- 新增 `OptimizationState`
- 建立最小节点：
  - `detect_mode_node`
  - `generate_prompt_node`
  - `finalize_node`
- 现有 `llm_client`、`prompt_builder`、`mode_detector` 不重写，只作为 node 内部依赖调用。

验收标准：

- `/api/optimize` 请求和响应结构保持兼容。
- 原有 basic / professional / planning 模式可用。
- 后端测试、前端测试和构建通过。

---

### Phase 2：Requirement Parser Agent

目标：新增需求解析节点，形成：

```text
raw_prompt → parsed_requirement → generate_prompt
```

实现内容：

- 新增 `parse_requirement_node`
- 定义 `ParsedRequirement` schema：
  - `intent`
  - `task_type`
  - `constraints`
  - `required_actions`
  - `outputs`
  - `missing_info`
- 使用 LLM 做结构化抽取。
- 提供 deterministic fallback，避免模型失败导致流程中断。

验收标准：

- 能识别“不改前端”“保留 plan 关键词”“输出修改说明”等硬约束。
- `parsed_requirement` 可在 DebugPanel 或接口 debug 字段中查看。
- 生成阶段能使用 `parsed_requirement`，减少约束遗漏。

---

### Phase 3：SelfCheck 与轻量评估

目标：在生成结果后加入本地自检，优先解决低级遗漏问题。

实现内容：

- 新增 `self_check_node`
- 检查：
  - constraints 是否覆盖
  - required_actions 是否覆盖
  - outputs 是否覆盖
  - 关键字是否保留
- 默认不调用大模型。
- 严重问题写入 `warnings` 和 `self_check`。

验收标准：

- 原始需求中的硬约束若被遗漏，能被 self_check 标记。
- 默认优化速度不明显下降。
- self_check 结果可用于后续 Refiner。

---

### Phase 4：Human-in-the-loop

目标：当需求缺少核心信息时，Graph 暂停并请求用户确认或补充。

实现内容：

- 在 `parse_requirement_node` 后增加条件边 `need_clarification`
- 当缺少关键输入时返回：

```json
{
  "status": "waiting_user",
  "run_id": "...",
  "question": {...}
}
```

- 前端展示确认卡片。
- 用户补充后通过 resume 接口继续执行。

验收标准：

- 缺少论文正文、待处理文本、目标格式等核心信息时，不直接盲目生成。
- 用户补充信息后可以继续原流程，而不是重新开始。

---

### Phase 5：迭代优化 Refiner

目标：实现评估驱动的 V1 → V2 迭代优化。

实现内容：

- 新增 `refine_prompt_node`
- 根据 `self_check` 或 `evaluation` 的问题定向修复。
- 增加停止条件：
  - `score >= 85`
  - `missing_constraints = 0`
  - `iteration >= max_iterations`
  - 分数提升小于阈值
- 默认手动触发；自动迭代作为质量优先模式。

验收标准：

- 迭代优化不是完全重写，而是保留上一版优点，修复明确问题。
- 历史记录能保存 V1 / V2 版本。
- 不出现无限循环。

---

### Phase 6：Trace 与可观测性

目标：让每次优化过程可解释、可调试、可展示。

实现内容：

- 每个 node 写入 trace：
  - node name
  - input summary
  - output summary
  - latency
  - warnings
  - model used
- DebugPanel 展示 Graph 执行路径。
- 后续可选接入 LangSmith。

验收标准：

- 能定位问题出在 Parser、Generator、SelfCheck、Evaluator 还是 Refiner。
- 能看到每个节点耗时，辅助解决速度问题。

---

## 6. Codex 执行约束

后续每次开发任务必须遵守：

1. 不要一次性实现所有 Phase。
2. 不要重写整个后端服务。
3. 优先复用现有 `llm_client`、`mode_detector`、`prompt_builder`、`evaluator`、`history`。
4. 默认优化链路不能变成多次大模型串行调用。
5. Judge / Refiner / 自动迭代必须是可选能力，不得默认拖慢普通优化。
6. 保持现有 API 响应结构兼容，除非任务明确要求版本升级。
7. 不做大规模前端重设计，只做必要的状态展示和交互补充。
8. 每个 Phase 完成后必须运行测试和构建。

---

## 7. 推荐的下一步任务

下一步只执行 **Phase 1：LangGraph Skeleton**。

目标不是提升生成质量，而是完成架构切换：

```text
现有 optimize 流程 → OptimizationGraph 调度
```

完成后再进入 Phase 2，实现 Requirement Parser Agent。

---

## 8. 项目展示目标

重构完成后，README 可以突出以下能力：

- 基于 LangGraph 的多阶段 Agent Workflow
- Requirement Parser Agent 结构化需求解析
- Prompt Generator Agent 模板驱动生成
- Prompt Evaluator Agent 多维质量评估
- Human-in-the-loop 交互式需求澄清
- 评估驱动的迭代优化闭环
- Graph Trace 可观测调试能力

最终目标：

```text
PromptClarifier 不只是提示词改写工具，而是一个用于学习和展示 LLM Agent Workflow 开发能力的实践项目。
```
