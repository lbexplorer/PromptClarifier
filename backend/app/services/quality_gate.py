from app.schemas.optimize_schema import PromptEvaluation, QualityGateResult, SelfCheckResult


MIN_SCORE_DELTA = 3
RISK_ORDER = {"low": 0, "medium": 1, "high": 2}


def compare_iteration_quality(
    *,
    previous_evaluation: PromptEvaluation,
    candidate_evaluation: PromptEvaluation,
    previous_self_check: SelfCheckResult,
    candidate_self_check: SelfCheckResult,
    min_delta: int = MIN_SCORE_DELTA,
) -> QualityGateResult:
    """Compare a candidate against the previous accepted version."""
    previous_score = _score(previous_evaluation)
    candidate_score = _score(candidate_evaluation)
    score_delta = candidate_score - previous_score
    previous_missing_count = len(previous_self_check.missing_items)
    candidate_missing_count = len(candidate_self_check.missing_items)
    risk_change = _risk_change(previous_evaluation, candidate_evaluation)
    blocking_issues: list[str] = []
    reasons: list[str] = []
    warnings: list[str] = []

    if candidate_missing_count > previous_missing_count:
        blocking_issues.append(
            f"硬约束遗漏增加：{previous_missing_count} -> {candidate_missing_count}"
        )

    if _risk_level(candidate_evaluation) > _risk_level(previous_evaluation):
        blocking_issues.append(f"语义风险升高：{risk_change}")

    if candidate_evaluation.semantic_findings and not candidate_evaluation.semantic_findings.intent_preserved:
        blocking_issues.append("候选版本未保留原始意图")

    if blocking_issues:
        return QualityGateResult(
            status="rejected",
            previous_score=previous_score,
            candidate_score=candidate_score,
            score_delta=score_delta,
            previous_missing_count=previous_missing_count,
            candidate_missing_count=candidate_missing_count,
            risk_change=risk_change,
            blocking_issues=blocking_issues,
        )

    missing_improved = candidate_missing_count < previous_missing_count
    if score_delta >= min_delta:
        reasons.append(f"评分提升 {score_delta} 分")
        if missing_improved:
            reasons.append(f"硬约束遗漏减少：{previous_missing_count} -> {candidate_missing_count}")
        return QualityGateResult(
            status="accepted",
            previous_score=previous_score,
            candidate_score=candidate_score,
            score_delta=score_delta,
            previous_missing_count=previous_missing_count,
            candidate_missing_count=candidate_missing_count,
            risk_change=risk_change,
            reasons=reasons,
        )

    if missing_improved:
        warnings.append(f"硬约束遗漏减少，但评分提升未达到 {min_delta} 分")
        return QualityGateResult(
            status="accepted_with_warning",
            previous_score=previous_score,
            candidate_score=candidate_score,
            score_delta=score_delta,
            previous_missing_count=previous_missing_count,
            candidate_missing_count=candidate_missing_count,
            risk_change=risk_change,
            reasons=[f"硬约束遗漏减少：{previous_missing_count} -> {candidate_missing_count}"],
            warnings=warnings,
        )

    return QualityGateResult(
        status="rejected",
        previous_score=previous_score,
        candidate_score=candidate_score,
        score_delta=score_delta,
        previous_missing_count=previous_missing_count,
        candidate_missing_count=candidate_missing_count,
        risk_change=risk_change,
        blocking_issues=[f"评分提升 {score_delta} 分，低于最小提升阈值 {min_delta} 分"],
    )


def _score(evaluation: PromptEvaluation) -> int:
    if evaluation.final_score is not None:
        return int(evaluation.final_score)
    return int(evaluation.overall_score)


def _risk_level(evaluation: PromptEvaluation) -> int:
    risk = evaluation.semantic_findings.risk_level if evaluation.semantic_findings else "low"
    return RISK_ORDER.get(risk, 0)


def _risk_change(previous: PromptEvaluation, candidate: PromptEvaluation) -> str:
    previous_risk = previous.semantic_findings.risk_level if previous.semantic_findings else "low"
    candidate_risk = candidate.semantic_findings.risk_level if candidate.semantic_findings else "low"
    return f"{previous_risk}->{candidate_risk}"
