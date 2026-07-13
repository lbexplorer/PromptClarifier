from app.schemas.optimize_schema import HumanGuidanceOption, HumanGuidanceResponse, PromptEvaluation, SelfCheckResult


LOW_SCORE_THRESHOLD = 75


def build_human_guidance(
    *,
    previous_self_check: SelfCheckResult,
    previous_evaluation: PromptEvaluation,
    user_feedback: str = "",
    rejected_reasons: list[str] | None = None,
) -> HumanGuidanceResponse:
    """Build rule-based guidance options before candidate generation."""
    if user_feedback.strip():
        return HumanGuidanceResponse(required=False, reason="用户已提供明确反馈")

    options = _build_options(previous_self_check, previous_evaluation, rejected_reasons or [])
    if not options:
        return HumanGuidanceResponse(required=False, reason="当前上下文已有明确修复方向")

    recommended_options = []
    for index, option in enumerate(options[:3]):
        recommended_options.append(option.model_copy(update={"recommended": index < 2}))

    return HumanGuidanceResponse(
        required=True,
        reason="需要用户确认下一轮优化方向",
        context_summary=_build_context_summary(previous_self_check, previous_evaluation),
        options=recommended_options,
        free_text_enabled=True,
    )


def format_guidance_answer(answer, guidance: HumanGuidanceResponse | None = None) -> str:
    """Render selected guidance into refiner-facing feedback text."""
    if not answer:
        return ""

    selected_labels = []
    option_map = {option.id: option.label for option in (guidance.options if guidance else [])}
    for option_id in answer.selected_options:
        selected_labels.append(option_map.get(option_id, option_id))

    parts = []
    if selected_labels:
        parts.append("用户选择的迭代方向：" + "、".join(selected_labels))
    if answer.custom_feedback.strip():
        parts.append("用户补充意见：" + answer.custom_feedback.strip())
    if answer.skipped and not parts:
        parts.append("用户跳过选择，使用系统默认建议。")

    return "\n".join(parts)


def _build_options(
    previous_self_check: SelfCheckResult,
    previous_evaluation: PromptEvaluation,
    rejected_reasons: list[str],
) -> list[HumanGuidanceOption]:
    options: list[HumanGuidanceOption] = []

    if previous_self_check.missing_items:
        options.append(
            HumanGuidanceOption(
                id="preserve_exact_details",
                label="保留更多原始细节",
                description="优先恢复路径、术语、原句、硬约束和 SelfCheck 遗漏项。",
                source="SelfCheck",
                priority="high",
            )
        )

    low_metrics = [metric for metric in previous_evaluation.metrics if metric.score < LOW_SCORE_THRESHOLD]
    low_metric_keys = {metric.key for metric in low_metrics}
    if {"structure", "actionability"} & low_metric_keys or _score(previous_evaluation) < LOW_SCORE_THRESHOLD:
        options.append(
            HumanGuidanceOption(
                id="improve_actionability",
                label="增强步骤和可执行性",
                description="补充执行顺序、目标边界、输出格式和验收标准。",
                source="分析结果",
                priority="medium",
            )
        )

    if previous_evaluation.semantic_findings and previous_evaluation.semantic_findings.risk_level in {"medium", "high"}:
        options.append(
            HumanGuidanceOption(
                id="reduce_freeform_drift",
                label="降低模型自由发挥",
                description="减少未提供信息的扩写，优先保持原始意图和事实边界。",
                source="分析结果",
                priority="medium",
            )
        )

    if rejected_reasons:
        options.append(
            HumanGuidanceOption(
                id="revise_rejected_strategy",
                label="重新选择修复策略",
                description="上一轮候选未通过质量门控，请确认更偏向保守恢复还是结构增强。",
                source="Quality Gate",
                priority="high",
            )
        )

    return _dedupe_options(options)[:3]


def _dedupe_options(options: list[HumanGuidanceOption]) -> list[HumanGuidanceOption]:
    seen = set()
    unique = []
    for option in options:
        if option.id in seen:
            continue
        seen.add(option.id)
        unique.append(option)
    return unique


def _build_context_summary(previous_self_check: SelfCheckResult, previous_evaluation: PromptEvaluation) -> str:
    score = _score(previous_evaluation)
    missing_count = len(previous_self_check.missing_items)
    risk = previous_evaluation.semantic_findings.risk_level if previous_evaluation.semantic_findings else "low"
    return f"上一版评分 {score} 分，SelfCheck 遗漏 {missing_count} 项，语义风险 {risk}。"


def _score(evaluation: PromptEvaluation) -> int:
    if evaluation.final_score is not None:
        return int(evaluation.final_score)
    return int(evaluation.overall_score)
