from dataclasses import dataclass

from app.schemas.optimize_schema import ParsedRequirement


@dataclass(frozen=True)
class PromptStrategy:
    """Final prompt generation strategy selected after requirement parsing."""

    mode: str
    task_type: str
    task_adapter: str
    output_shape: str
    confidence: float
    reasons: list[str]


PLANNING_SIGNALS = ("阶段", "步骤", "计划", "规划", "里程碑", "交付物", "验收标准", "拆解")
ENGINEERING_ANALYSIS_SIGNALS = ("分析", "评估", "对比", "机制", "如何实现", "可借鉴", "输出控制", "实现路径")
ENGINEERING_IMPLEMENTATION_SIGNALS = ("实现", "修复", "修改", "重构", "新增", "添加", "调试", "测试", "验证", "运行")
DOCUMENT_SIGNALS = ("Word", "word", "docx", "DOCX", "PDF", "pdf", "模板", "文档", "论文", "格式", "排版", "编号")
STRUCTURED_SIGNALS = ("输出格式", "约束", "要求", "流程", "交付物", "验收标准", "角色", "目标")
SHORT_PROFESSIONAL_PROMPT_CHARS = 220


def route_prompt_strategy(
    *,
    raw_prompt: str,
    requested_mode: str,
    resolved_mode: str,
    task_type: str,
    parsed_requirement: ParsedRequirement | None,
) -> PromptStrategy:
    """Select the final mode, task type, adapter, and output shape.

    The router is deterministic in this version. It uses the parser output as
    evidence and keeps the user-selected mode as the optimization-depth lock.
    """
    text = raw_prompt.strip()
    requested = (requested_mode or "auto").strip().lower() or "auto"
    mode = (resolved_mode or "basic").strip().lower() or "basic"
    reasons: list[str] = []

    parser_text = _flatten_parsed_requirement(parsed_requirement)
    combined = f"{text}\n{parser_text}"

    if requested == "auto" and _contains_any(combined, PLANNING_SIGNALS):
        mode = "planning"
        reasons.append("auto mode 命中规划信号")

    if mode == "planning":
        return PromptStrategy(
            mode=mode,
            task_type=_route_planning_task_type(task_type),
            task_adapter="general_structured",
            output_shape="markdown_step_plan",
            confidence=0.86,
            reasons=reasons or ["规划模式使用阶段/步骤/交付物结构"],
        )

    if _is_engineering_task(task_type, combined, parsed_requirement):
        output_shape = _output_shape_for_mode(mode, text)
        shape_reasons = _output_shape_reasons(output_shape)
        if _contains_any(combined, ENGINEERING_ANALYSIS_SIGNALS) and not _dominant_implementation_intent(combined, parsed_requirement):
            return PromptStrategy(
                mode=mode,
                task_type="engineering_analysis",
                task_adapter="engineering_analysis",
                output_shape=output_shape,
                confidence=0.88,
                reasons=reasons + shape_reasons + ["命中工程分析/机制评估信号"],
            )

        return PromptStrategy(
            mode=mode,
            task_type="engineering_implementation",
            task_adapter="engineering_implementation",
            output_shape=output_shape,
            confidence=0.84,
            reasons=reasons + shape_reasons + ["命中工程实现/修复/验证信号"],
        )

    if _is_document_task(task_type, combined):
        output_shape = _output_shape_for_mode(mode, text)
        return PromptStrategy(
            mode=mode,
            task_type="document_task",
            task_adapter="document_task",
            output_shape=output_shape,
            confidence=0.82,
            reasons=reasons + _output_shape_reasons(output_shape) + ["命中文档/格式/模板信号"],
        )

    if _contains_any(combined, STRUCTURED_SIGNALS) or task_type == "structured_task":
        output_shape = _output_shape_for_mode(mode, text)
        return PromptStrategy(
            mode=mode,
            task_type="structured_task",
            task_adapter="general_structured",
            output_shape=output_shape,
            confidence=0.74,
            reasons=reasons + _output_shape_reasons(output_shape) + ["命中结构化任务信号"],
        )

    output_shape = "paragraph_light" if mode == "basic" else _output_shape_for_mode(mode, text)
    return PromptStrategy(
        mode=mode,
        task_type="simple_task",
        task_adapter="",
        output_shape=output_shape,
        confidence=0.66,
        reasons=reasons + _output_shape_reasons(output_shape) + ["未命中复杂任务信号，使用通用轻量策略"],
    )


def _route_planning_task_type(task_type: str) -> str:
    if task_type in {"engineering_task", "engineering_analysis", "engineering_implementation"}:
        return "engineering_implementation"
    if task_type == "document_task":
        return "document_task"
    return "structured_task"


def _output_shape_for_mode(mode: str, raw_prompt: str = "") -> str:
    if mode == "basic":
        return "paragraph_light"
    if mode == "planning":
        return "markdown_step_plan"
    if mode in {"professional", "structured", "codex", "document"} and _is_short_prompt(raw_prompt):
        return "markdown_task_spec_compact"
    return "markdown_task_spec"


def _output_shape_reasons(output_shape: str) -> list[str]:
    if output_shape == "markdown_task_spec_compact":
        return ["短输入专业改写使用紧凑结构"]
    return []


def _is_short_prompt(raw_prompt: str) -> bool:
    compact_text = "".join((raw_prompt or "").split())
    return 0 < len(compact_text) <= SHORT_PROFESSIONAL_PROMPT_CHARS


def _is_document_task(task_type: str, text: str) -> bool:
    return task_type == "document_task" or _contains_any(text, DOCUMENT_SIGNALS)


def _is_engineering_task(task_type: str, text: str, parsed_requirement: ParsedRequirement | None) -> bool:
    if task_type in {"engineering_task", "engineering_analysis", "engineering_implementation"}:
        return True
    if parsed_requirement and parsed_requirement.file_paths:
        return True
    return any(signal in text for signal in ("代码", "项目", "接口", "前端", "后端", "测试", "pytest", "git", "GitHub"))


def _dominant_implementation_intent(text: str, parsed_requirement: ParsedRequirement | None) -> bool:
    if _contains_any(text, ("分析", "评估", "对比", "可借鉴", "机制", "如何实现")):
        return False
    if parsed_requirement:
        action_types = {str(action.get("type", "")) for action in parsed_requirement.actions}
        if action_types & {"modify_text", "insert_text", "generate", "check"} and _contains_any(text, ENGINEERING_IMPLEMENTATION_SIGNALS):
            return True
    return _contains_any(text, ENGINEERING_IMPLEMENTATION_SIGNALS) and not _contains_any(text, ("分析", "评估", "对比", "可借鉴"))


def _flatten_parsed_requirement(parsed_requirement: ParsedRequirement | None) -> str:
    if parsed_requirement is None:
        return ""

    values: list[str] = [
        parsed_requirement.intent,
        parsed_requirement.task_type,
        parsed_requirement.summary,
        *parsed_requirement.outputs,
        *parsed_requirement.required_actions,
        *parsed_requirement.file_paths,
        *parsed_requirement.source_terms,
        *parsed_requirement.original_sentences,
    ]
    for collection in (parsed_requirement.key_facts, parsed_requirement.actions, parsed_requirement.constraints, parsed_requirement.variables):
        for item in collection:
            values.extend(str(value) for value in item.values() if value)

    return "\n".join(value for value in values if value)


def _contains_any(text: str, signals: tuple[str, ...]) -> bool:
    return any(signal in text for signal in signals)
