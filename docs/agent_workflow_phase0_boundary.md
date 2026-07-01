# Agent Workflow Phase 0 Boundary Confirmation

> 用途：确认 LangGraph 接入前的开发边界，确保后续 Phase 1 只做架构骨架迁移，不混入业务能力升级。

## 1. 阶段目标

Phase 0 的目标不是写业务代码，而是明确后续开发边界：

- 确认是否允许引入 LangGraph。
- 确认 Phase 1 的最小实现范围。
- 确认哪些接口、响应字段和用户可见行为必须保持不变。
- 确认哪些能力必须延后到后续 Phase。

完成 Phase 0 后，后续开发应能直接按本文边界执行 Phase 1。

---

## 2. 当前系统边界

当前 `/api/optimize` 主流程为：

```text
OptimizeRequest
    ↓
optimize_prompt(request)
    ↓
ManualModeDetector.detect()
    ↓
generate_llm_result()
    ↓
OptimizeResponse
```

当前核心文件：

- `backend/app/api/optimize.py`：API 路由入口。
- `backend/app/services/prompt_optimizer.py`：优化响应组装入口。
- `backend/app/services/mode_detector.py`：mode 与 task_type 解析。
- `backend/app/services/llm_client.py`：Mock / OpenAI-compatible 模型调用。
- `backend/app/schemas/optimize_schema.py`：请求与响应结构。
- `backend/app/services/prompt_evaluation.py`：独立评估能力，当前不在默认优化链路中执行。

---

## 3. 依赖边界

Phase 1 允许新增：

- `langgraph`

Phase 1 不应新增：

- LangSmith。
- 向量数据库。
- 任务队列。
- 数据库持久化。
- 新的前端状态管理库。
- 新的 LLM SDK 封装层。

依赖原则：

- LangGraph 只用于流程编排。
- 现有 `llm_client` 仍负责模型调用。
- 现有 `mode_detector` 仍负责 mode 解析。
- 现有 Pydantic schema 仍负责 API 请求和响应校验。

---

## 4. Phase 1 允许做的事

Phase 1 只允许实现 LangGraph Skeleton：

- 新增 `backend/app/graphs/optimization_graph.py`。
- 定义最小 `OptimizationState`。
- 实现 `detect_mode_node`。
- 实现 `generate_prompt_node`。
- 实现 `finalize_node`。
- 将 `optimize_prompt(request)` 内部切换为调用 Graph。
- 为 Graph 主流程补充最小测试。
- 更新 README、开发记录和必要的项目文档。

Phase 1 的 Graph 流程固定为：

```text
detect_mode_node
    ↓
generate_prompt_node
    ↓
finalize_node
```

---

## 5. Phase 1 禁止做的事

Phase 1 不允许引入以下能力：

- `parse_requirement_node`。
- `self_check_node`。
- `evaluate_prompt_node`。
- `refine_prompt_node`。
- Human-in-the-loop 暂停与恢复。
- 自动迭代优化。
- 默认调用 `/api/evaluate` 或 Judge。
- 大规模前端重设计。
- 改变历史记录数据结构。
- 改变默认模型路由策略。

这些能力分别进入后续 Phase，不能在 Phase 1 顺手实现。

---

## 6. API 兼容边界

Phase 1 必须保持 `POST /api/optimize` 请求结构不变：

```json
{
  "raw_prompt": "用户输入的原始需求",
  "mode": "auto"
}
```

Phase 1 必须保持 `OptimizeResponse` 字段不变：

```text
mode
model
task_type
optimized_prompt
clarification
full_text
evaluation
```

Phase 1 默认要求：

- `evaluation` 仍为 `None`。
- `full_text` 格式不变。
- 空输入仍返回 400。
- 已配置模型失败仍返回 502。
- Mock 模式仍可本地运行。

如需新增 Graph trace，不得直接加入默认 `OptimizeResponse`，应等待后续 Debug / Trace 阶段。

---

## 7. 状态对象边界

Phase 1 的 `OptimizationState` 只需要包含最小字段：

```python
class OptimizationState(TypedDict, total=False):
    raw_prompt: str
    requested_mode: str
    resolved_mode: str
    task_type: str
    model: str
    optimized_prompt: str
    clarification: Clarification
    full_text: str
    response: OptimizeResponse
    warnings: list[str]
    trace: list[dict]
```

Phase 1 可以记录 `trace`，但 trace 仅用于内部测试或后续 debug 扩展，不进入默认 API 响应。

---

## 8. 测试边界

Phase 1 至少需要验证：

- 默认 Mock 响应结构不变。
- `auto`、`basic`、`professional`、`planning` 模式仍可用。
- pro model routing 行为不变。
- `/api/optimize` 默认不执行评估。
- LLMClientError 仍由 API 层转换为 502。
- Graph 主流程能返回 `OptimizeResponse`。

推荐运行：

```powershell
cd backend
python -m unittest discover -s tests
```

```powershell
cd frontend
npm run build
```

如果依赖尚未安装，应先安装后端依赖并记录实际验证情况。

---

## 9. 完成标准

Phase 0 完成后，应满足：

- 后续 Phase 1 开发者知道只做 Graph Skeleton。
- 后续 Phase 1 开发者知道哪些功能不能顺手加入。
- API 兼容要求明确。
- 依赖新增范围明确。
- 测试和文档更新要求明确。

Phase 1 开始前无需再讨论架构方向，除非决定不引入 LangGraph。

---

## 10. 下一步任务

```text
执行 Phase 1：LangGraph Skeleton。
新增 langgraph 依赖和 backend/app/graphs/optimization_graph.py，
将 optimize_prompt(request) 内部迁移为调用 OptimizationGraph，
保持 /api/optimize 请求响应结构和用户可见行为不变。
不实现 Parser、SelfCheck、Human-in-the-loop、Refiner 或 Trace UI。
完成后运行后端测试和前端构建，并更新 README 与 docs/开发记录.md。
```
