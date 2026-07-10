from app.schemas.optimize_schema import (
    Clarification,
    IterationCandidate,
    IterationDecision,
    IterationRequest,
    IterationResponse,
    ParsedRequirement,
    PromptEvaluation,
    QualityGateResult,
    SelfCheckResult,
)
from app.services.llm_client import LLMOutputFormatError, generate_llm_result, select_model_label
from app.services.human_guidance import build_human_guidance, format_guidance_answer
from app.services.prompt_evaluation import evaluate_prompt
from app.services.quality_gate import compare_iteration_quality
from app.services.requirement_parser import build_parsed_requirement_context, parse_requirement
from app.services.requirement_self_check import run_requirement_self_check


MAX_ITERATION_ROUNDS = 3
TARGET_SCORE = 85
REFINEMENT_STRATEGIES = [
    ("constraint_recovery", "优先恢复路径、术语、原句、硬约束和 SelfCheck 遗漏项。"),
    ("structure_actionability", "优先提升结构、步骤清晰度、执行顺序和可操作性。"),
    ("concise_integrated", "在不丢关键事实的前提下提升简洁度和整体表达。"),
]


def iterate_prompt(request: IterationRequest) -> IterationResponse:
    """Run one user-triggered V1 -> V2 refinement pass."""
    raw_prompt = request.raw_prompt.strip()
    previous_prompt = request.previous_optimized_prompt.strip()
    previous_version = max(1, int(request.version or 1))
    mode = (request.mode or "basic").strip().lower() or "basic"
    task_type = (request.task_type or "simple_task").strip() or "simple_task"
    evaluator_mode = request.evaluator_mode or "rule_embedding_judge"

    parsed_requirement = parse_requirement(raw_prompt, mode, task_type)
    previous_self_check = run_requirement_self_check(previous_prompt, parsed_requirement)
    previous_evaluation = request.evaluation or evaluate_prompt(
        raw_prompt=raw_prompt,
        optimized_prompt=previous_prompt,
        mode=mode,
        task_type=task_type,
        evaluator_mode=evaluator_mode,
    )
    initial_decision = decide_need_refine(
        previous_self_check=previous_self_check,
        previous_evaluation=previous_evaluation,
        user_feedback=request.user_feedback,
        previous_version=previous_version,
    )
    if not initial_decision.should_refine:
        quality_gate = QualityGateResult(
            status="accepted",
            previous_score=_score(previous_evaluation),
            candidate_score=_score(previous_evaluation),
            score_delta=0,
            previous_missing_count=len(previous_self_check.missing_items),
            candidate_missing_count=len(previous_self_check.missing_items),
            risk_change=_risk_change(previous_evaluation, previous_evaluation),
            reasons=[initial_decision.stopping_reason or "无需继续修复"],
        )
        return _build_iteration_response(
            status="completed",
            mode=mode,
            task_type=task_type,
            previous_version=previous_version,
            optimized_prompt=previous_prompt,
            clarification=Clarification(confirmed=["上一版提示词已达到当前迭代停止条件"], missing=[]),
            evaluation=previous_evaluation,
            previous_evaluation=previous_evaluation,
            parsed_requirement=parsed_requirement,
            self_check=previous_self_check,
            previous_self_check=previous_self_check,
            refinement_instruction="",
            decision=initial_decision,
            quality_gate=quality_gate,
            candidates=[],
            selected_candidate_id=None,
            guidance=None,
            active_version=previous_version,
        )

    guidance = build_human_guidance(
        previous_self_check=previous_self_check,
        previous_evaluation=previous_evaluation,
        user_feedback=request.user_feedback,
        rejected_reasons=_quality_gate_rejected_reasons(request.previous_quality_gate),
    )
    if guidance.required and request.guidance_answer is None:
        decision = IterationDecision(
            should_refine=True,
            reasons=["需要用户确认下一轮优化方向"],
        )
        quality_gate = QualityGateResult(
            status="guidance_required",
            previous_score=_score(previous_evaluation),
            candidate_score=_score(previous_evaluation),
            score_delta=0,
            previous_missing_count=len(previous_self_check.missing_items),
            candidate_missing_count=len(previous_self_check.missing_items),
            risk_change=_risk_change(previous_evaluation, previous_evaluation),
            reasons=["等待用户选择迭代优化方向"],
        )
        return _build_iteration_response(
            status="guidance_required",
            mode=mode,
            task_type=task_type,
            previous_version=previous_version,
            optimized_prompt=previous_prompt,
            clarification=Clarification(confirmed=["需要用户确认下一轮优化方向"], missing=[]),
            evaluation=previous_evaluation,
            previous_evaluation=previous_evaluation,
            parsed_requirement=parsed_requirement,
            self_check=previous_self_check,
            previous_self_check=previous_self_check,
            refinement_instruction="",
            decision=decision,
            quality_gate=quality_gate,
            candidates=[],
            selected_candidate_id=None,
            guidance=guidance,
            active_version=previous_version,
        )

    guidance_feedback = format_guidance_answer(request.guidance_answer, guidance)
    merged_feedback = "\n".join([item for item in [request.user_feedback.strip(), guidance_feedback] if item])
    decision = decide_need_refine(
        previous_self_check=previous_self_check,
        previous_evaluation=previous_evaluation,
        user_feedback=merged_feedback,
        previous_version=previous_version,
    )
    refinement_instruction = build_refinement_instruction(
        raw_prompt=raw_prompt,
        previous_optimized_prompt=previous_prompt,
        parsed_requirement=parsed_requirement,
        previous_self_check=previous_self_check,
        previous_evaluation=previous_evaluation,
        user_feedback=merged_feedback,
    )

    if decision.should_refine:
        candidates = _generate_candidates(
            raw_prompt=raw_prompt,
            previous_optimized_prompt=previous_prompt,
            parsed_requirement=parsed_requirement,
            previous_self_check=previous_self_check,
            previous_evaluation=previous_evaluation,
            user_feedback=merged_feedback,
            mode=mode,
            task_type=task_type,
            evaluator_mode=evaluator_mode,
            candidate_count=request.candidate_count,
        )
        selected_candidate = _select_best_candidate(candidates)
        if selected_candidate:
            selected_candidate.selected = True
            selected_candidate.status = "selected"
            optimized_prompt = selected_candidate.optimized_prompt
            clarification = selected_candidate.clarification
            self_check = selected_candidate.self_check
            evaluation = selected_candidate.evaluation
            quality_gate = selected_candidate.quality_gate
            next_version = previous_version + 1
            active_version = next_version
            selected_candidate_id = selected_candidate.candidate_id
        else:
            optimized_prompt = previous_prompt
            clarification = Clarification(
                confirmed=["本轮候选均未通过质量门控，已保留上一版提示词"],
                missing=[],
            )
            self_check = previous_self_check
            evaluation = previous_evaluation
            quality_gate = _build_rejected_quality_gate(previous_evaluation, previous_self_check, candidates)
            next_version = previous_version
            active_version = previous_version
            selected_candidate_id = None
    else:
        optimized_prompt = previous_prompt
        clarification = Clarification(
            confirmed=["上一版提示词已达到当前迭代停止条件"],
            missing=[],
        )
        next_version = previous_version
        active_version = previous_version
        candidates = []
        selected_candidate_id = None
        self_check = previous_self_check
        evaluation = previous_evaluation
        quality_gate = QualityGateResult(
            status="accepted",
            previous_score=_score(previous_evaluation),
            candidate_score=_score(previous_evaluation),
            score_delta=0,
            previous_missing_count=len(previous_self_check.missing_items),
            candidate_missing_count=len(previous_self_check.missing_items),
            risk_change=_risk_change(previous_evaluation, previous_evaluation),
            reasons=[decision.stopping_reason or "无需继续修复"],
        )
    full_text = _build_iteration_full_text(
        version=next_version,
        optimized_prompt=optimized_prompt,
        clarification=clarification,
        evaluation=evaluation,
        decision=decision,
    )

    return _build_iteration_response(
        status="completed",
        mode=mode,
        task_type=task_type,
        previous_version=previous_version,
        optimized_prompt=optimized_prompt,
        clarification=clarification,
        evaluation=evaluation,
        previous_evaluation=previous_evaluation,
        parsed_requirement=parsed_requirement,
        self_check=self_check,
        previous_self_check=previous_self_check,
        refinement_instruction=refinement_instruction,
        decision=decision,
        quality_gate=quality_gate,
        candidates=candidates,
        selected_candidate_id=selected_candidate_id,
        guidance=guidance.model_copy(update={"required": False}) if guidance else None,
        active_version=active_version,
        full_text=full_text,
    )


def _build_iteration_response(
    *,
    status: str,
    mode: str,
    task_type: str,
    previous_version: int,
    optimized_prompt: str,
    clarification: Clarification,
    evaluation: PromptEvaluation,
    previous_evaluation: PromptEvaluation,
    parsed_requirement: ParsedRequirement,
    self_check: SelfCheckResult,
    previous_self_check: SelfCheckResult,
    refinement_instruction: str,
    decision: IterationDecision,
    quality_gate: QualityGateResult,
    candidates: list[IterationCandidate],
    selected_candidate_id: str | None,
    guidance,
    active_version: int,
    full_text: str | None = None,
) -> IterationResponse:
    resolved_full_text = full_text or _build_iteration_full_text(
        version=active_version,
        optimized_prompt=optimized_prompt,
        clarification=clarification,
        evaluation=evaluation,
        decision=decision,
    )
    return IterationResponse(
        status=status,
        mode=mode,
        model=select_model_label(task_type),
        task_type=task_type,
        version=active_version,
        previous_version=previous_version,
        active_version=active_version,
        candidate_version=previous_version + 1,
        optimized_prompt=optimized_prompt,
        clarification=clarification,
        full_text=resolved_full_text,
        evaluation=evaluation,
        previous_evaluation=previous_evaluation,
        parsed_requirement=parsed_requirement,
        self_check=self_check,
        previous_self_check=previous_self_check,
        refinement_instruction=refinement_instruction,
        decision=decision,
        quality_gate=quality_gate,
        candidates=candidates,
        selected_candidate_id=selected_candidate_id,
        guidance=guidance,
    )


def decide_need_refine(
    *,
    previous_self_check: SelfCheckResult,
    previous_evaluation: PromptEvaluation,
    user_feedback: str,
    previous_version: int,
) -> IterationDecision:
    """Decide whether one more refinement pass is useful."""
    completed_rounds = max(0, previous_version - 1)
    if completed_rounds >= MAX_ITERATION_ROUNDS:
        return IterationDecision(
            should_refine=False,
            reasons=[],
            stopping_reason=f"已达到最大迭代轮次 {MAX_ITERATION_ROUNDS} 轮",
        )

    reasons = []
    if previous_self_check.missing_items:
        reasons.append(f"SelfCheck 发现 {len(previous_self_check.missing_items)} 个关键项遗漏")

    score = previous_evaluation.final_score
    if score is None:
        score = previous_evaluation.overall_score
    if score < TARGET_SCORE:
        reasons.append(f"分析评分 {score} 低于目标阈值 {TARGET_SCORE}")

    if user_feedback.strip():
        reasons.append("用户提供了下一轮优化反馈")

    if not reasons:
        return IterationDecision(
            should_refine=False,
            reasons=[],
            stopping_reason="上一版已满足当前迭代质量阈值",
        )

    return IterationDecision(should_refine=True, reasons=reasons)


def build_refinement_instruction(
    *,
    raw_prompt: str,
    previous_optimized_prompt: str,
    parsed_requirement: ParsedRequirement,
    previous_self_check: SelfCheckResult,
    previous_evaluation: PromptEvaluation,
    user_feedback: str = "",
) -> str:
    """Build the refiner input with raw requirement as the quality anchor."""
    sections = [
        ("任务", "请基于原始需求和结构化需求，对上一版优化提示词做一次定向修复，生成 V2。"),
        ("原始需求", raw_prompt.strip()),
        ("结构化需求摘要", build_parsed_requirement_context(parsed_requirement)),
        ("上一版优化提示词", previous_optimized_prompt.strip()),
        ("SelfCheck 遗漏项", _format_self_check_missing(previous_self_check)),
        ("分析结果摘要", _format_evaluation_summary(previous_evaluation)),
        ("用户反馈", user_feedback.strip() or "无"),
        (
            "修复要求",
            "\n".join(
                [
                    "1. 以原始需求和结构化需求为最高优先级，不要沿着上一版的错误继续扩写。",
                    "2. 必须恢复 SelfCheck 标记的 preserve=exact 或 high importance 内容。",
                    "3. 根据分析结果修复完整性、约束保留、可执行性和语义偏离问题。",
                    "4. 保留上一版中已经正确的结构和表达，不做无约束重写。",
                    "5. 不编造原始需求没有的信息；信息不足时写入 clarification.missing。",
                    "6. 输出仍必须符合优化接口要求：optimized_prompt + clarification.confirmed/missing。",
                ]
            ),
        ),
    ]
    return "\n\n".join(f"## {title}\n{content}" for title, content in sections if content)


def build_strategy_refinement_instruction(
    *,
    strategy: str,
    strategy_goal: str,
    raw_prompt: str,
    previous_optimized_prompt: str,
    parsed_requirement: ParsedRequirement,
    previous_self_check: SelfCheckResult,
    previous_evaluation: PromptEvaluation,
    user_feedback: str = "",
) -> str:
    base_instruction = build_refinement_instruction(
        raw_prompt=raw_prompt,
        previous_optimized_prompt=previous_optimized_prompt,
        parsed_requirement=parsed_requirement,
        previous_self_check=previous_self_check,
        previous_evaluation=previous_evaluation,
        user_feedback=user_feedback,
    )
    return (
        f"{base_instruction}\n\n"
        "## 候选策略\n"
        f"- strategy: {strategy}\n"
        f"- goal: {strategy_goal}\n"
        "请只围绕该策略生成一个候选版本，避免和其他策略重复。"
    )


def _generate_candidates(
    *,
    raw_prompt: str,
    previous_optimized_prompt: str,
    parsed_requirement: ParsedRequirement,
    previous_self_check: SelfCheckResult,
    previous_evaluation: PromptEvaluation,
    user_feedback: str,
    mode: str,
    task_type: str,
    evaluator_mode: str,
    candidate_count: int,
) -> list[IterationCandidate]:
    candidates: list[IterationCandidate] = []
    for index, (strategy, strategy_goal) in enumerate(REFINEMENT_STRATEGIES[:candidate_count], start=1):
        instruction = build_strategy_refinement_instruction(
            strategy=strategy,
            strategy_goal=strategy_goal,
            raw_prompt=raw_prompt,
            previous_optimized_prompt=previous_optimized_prompt,
            parsed_requirement=parsed_requirement,
            previous_self_check=previous_self_check,
            previous_evaluation=previous_evaluation,
            user_feedback=user_feedback,
        )
        try:
            optimized_prompt, clarification = generate_llm_result(instruction, mode, task_type)
        except LLMOutputFormatError as exc:
            candidates.append(
                _build_generation_failed_candidate(
                    candidate_id=f"candidate-{index}",
                    strategy=strategy,
                    previous_evaluation=previous_evaluation,
                    previous_self_check=previous_self_check,
                    error_message=str(exc),
                )
            )
            continue

        self_check = run_requirement_self_check(optimized_prompt, parsed_requirement)
        evaluation = evaluate_prompt(
            raw_prompt=raw_prompt,
            optimized_prompt=optimized_prompt,
            mode=mode,
            task_type=task_type,
            evaluator_mode=evaluator_mode,
        )
        quality_gate = compare_iteration_quality(
            previous_evaluation=previous_evaluation,
            candidate_evaluation=evaluation,
            previous_self_check=previous_self_check,
            candidate_self_check=self_check,
        )
        candidates.append(
            IterationCandidate(
                candidate_id=f"candidate-{index}",
                strategy=strategy,
                optimized_prompt=optimized_prompt,
                clarification=clarification,
                evaluation=evaluation,
                self_check=self_check,
                quality_gate=quality_gate,
            )
        )
    return candidates


def _build_generation_failed_candidate(
    *,
    candidate_id: str,
    strategy: str,
    previous_evaluation: PromptEvaluation,
    previous_self_check: SelfCheckResult,
    error_message: str,
) -> IterationCandidate:
    quality_gate = QualityGateResult(
        status="rejected",
        previous_score=_score(previous_evaluation),
        candidate_score=_score(previous_evaluation),
        score_delta=0,
        previous_missing_count=len(previous_self_check.missing_items),
        candidate_missing_count=len(previous_self_check.missing_items),
        risk_change=_risk_change(previous_evaluation, previous_evaluation),
        blocking_issues=[f"候选生成失败：{error_message}"],
    )
    return IterationCandidate(
        candidate_id=candidate_id,
        strategy=strategy,
        optimized_prompt="",
        clarification=Clarification(confirmed=[], missing=[error_message]),
        evaluation=previous_evaluation,
        self_check=SelfCheckResult(passed=False, warnings=[error_message]),
        quality_gate=quality_gate,
        status="generation_failed",
        error=error_message,
    )


def _select_best_candidate(candidates: list[IterationCandidate]) -> IterationCandidate | None:
    acceptable = [
        candidate
        for candidate in candidates
        if candidate.quality_gate.status in {"accepted", "accepted_with_warning"}
    ]
    if not acceptable:
        return None

    return sorted(acceptable, key=_candidate_rank, reverse=True)[0]


def _candidate_rank(candidate: IterationCandidate) -> tuple[int, int, int, int, int]:
    gate = candidate.quality_gate
    status_rank = 2 if gate.status == "accepted" else 1
    hard_constraint_improvement = gate.previous_missing_count - gate.candidate_missing_count
    risk_rank = -_risk_level(candidate.evaluation)
    warning_rank = -len(gate.warnings)
    return (status_rank, hard_constraint_improvement, gate.score_delta, risk_rank, warning_rank)


def _build_rejected_quality_gate(
    previous_evaluation: PromptEvaluation,
    previous_self_check: SelfCheckResult,
    candidates: list[IterationCandidate],
) -> QualityGateResult:
    blocking_issues = []
    for candidate in candidates:
        blocking_issues.extend(
            f"{candidate.candidate_id}: {issue}" for issue in candidate.quality_gate.blocking_issues
        )
    return QualityGateResult(
        status="rejected",
        previous_score=_score(previous_evaluation),
        candidate_score=_score(previous_evaluation),
        score_delta=0,
        previous_missing_count=len(previous_self_check.missing_items),
        candidate_missing_count=len(previous_self_check.missing_items),
        risk_change=_risk_change(previous_evaluation, previous_evaluation),
        blocking_issues=blocking_issues or ["本轮候选均未通过质量门控"],
    )


def _quality_gate_rejected_reasons(quality_gate: QualityGateResult | None) -> list[str]:
    if not quality_gate or quality_gate.status != "rejected":
        return []
    return (quality_gate.blocking_issues or quality_gate.reasons or [])[:3]


def _format_self_check_missing(self_check: SelfCheckResult) -> str:
    if not self_check.missing_items:
        return "无"

    lines = []
    for item in self_check.missing_items[:12]:
        lines.append(f"- [{item.source}] {item.value}（{item.reason}）")
    return "\n".join(lines)


def _score(evaluation: PromptEvaluation) -> int:
    if evaluation.final_score is not None:
        return int(evaluation.final_score)
    return int(evaluation.overall_score)


def _risk_level(evaluation: PromptEvaluation) -> int:
    risk_order = {"low": 0, "medium": 1, "high": 2}
    risk = evaluation.semantic_findings.risk_level if evaluation.semantic_findings else "low"
    return risk_order.get(risk, 0)


def _risk_change(previous: PromptEvaluation, candidate: PromptEvaluation) -> str:
    previous_risk = previous.semantic_findings.risk_level if previous.semantic_findings else "low"
    candidate_risk = candidate.semantic_findings.risk_level if candidate.semantic_findings else "low"
    return f"{previous_risk}->{candidate_risk}"


def _format_evaluation_summary(evaluation: PromptEvaluation) -> str:
    score = evaluation.final_score if evaluation.final_score is not None else evaluation.overall_score
    lines = [
        f"- 评分：{score}/100",
        f"- 等级：{evaluation.final_level or evaluation.level}",
        f"- 摘要：{evaluation.judge_result.explanation if evaluation.judge_result else evaluation.summary}",
    ]

    for metric in sorted(evaluation.metrics, key=lambda item: item.score)[:3]:
        suggestion = "；".join(metric.suggestions[:2]) or "暂无建议"
        lines.append(f"- {metric.label}：{metric.score} 分，建议：{suggestion}")

    if evaluation.semantic_findings:
        lines.append(
            f"- 语义风险：{evaluation.semantic_findings.risk_level}，"
            f"相似度：{evaluation.semantic_findings.similarity_score}"
        )

    for note in evaluation.calibration_notes[:3]:
        lines.append(f"- 校准提示：{note}")

    return "\n".join(lines)


def _build_iteration_full_text(
    *,
    version: int,
    optimized_prompt: str,
    clarification: Clarification,
    evaluation: PromptEvaluation,
    decision: IterationDecision,
) -> str:
    confirmed = "、".join(clarification.confirmed)
    missing = "、".join(clarification.missing)
    score = evaluation.final_score if evaluation.final_score is not None else evaluation.overall_score
    reasons = "；".join(decision.reasons) if decision.reasons else decision.stopping_reason or "无需继续修复"
    return (
        f"【迭代优化 V{version}】\n"
        f"{optimized_prompt}\n\n"
        "【需求澄清】\n"
        f"已明确：{confirmed}。\n"
        f"仍需补充：{missing}。\n\n"
        "【迭代分析】\n"
        f"本轮评分：{score}分。\n"
        f"修复依据：{reasons}。"
    )
