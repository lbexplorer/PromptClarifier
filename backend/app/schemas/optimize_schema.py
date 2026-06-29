from pydantic import BaseModel, Field


class OptimizeRequest(BaseModel):
    """Request body accepted by POST /api/optimize.

    Attributes:
        raw_prompt: Original requirement or prompt entered by the user.
        mode: Frontend-selected optimization mode. Defaults to ``auto`` and is
        resolved by the backend before template selection.
    """

    raw_prompt: str = Field(..., description="用户输入的原始需求")
    mode: str = Field("auto", description="优化模式，默认 auto")


class EvaluationRequest(BaseModel):
    """Request body accepted by POST /api/evaluate."""

    raw_prompt: str = Field("", description="用户输入的原始需求")
    optimized_prompt: str = Field(..., description="需要分析的优化后提示词")
    mode: str = Field("basic", description="优化后提示词对应的模式")
    task_type: str = Field("simple_task", description="优化后提示词对应的任务类型")
    evaluator_mode: str = Field("rule_embedding_judge", description="评估器组合模式")


class Clarification(BaseModel):
    """Clarification summary returned with every optimized prompt.

    Attributes:
        confirmed: Information already clear enough to execute.
        missing: Information that should be supplied to improve result quality.
    """

    confirmed: list[str]
    missing: list[str]


class EvaluationMetric(BaseModel):
    """One prompt quality dimension produced by an evaluator."""

    key: str
    label: str
    score: int
    level: str
    evidence: list[str]
    suggestions: list[str]


class SemanticEvaluation(BaseModel):
    """Semantic comparison between original and optimized prompts."""

    similarity_score: float
    intent_preserved: bool
    predicted_task_type: str
    risk_level: str
    risk_reasons: list[str]
    judge_context: dict[str, object]


class JudgeResult(BaseModel):
    """LLM-as-judge or fallback comprehensive judgment."""

    judge_source: str
    judge_score: int
    confidence: float
    verdict: str
    explanation: str
    suggestions: list[str]
    risk_flags: list[str]


class PromptEvaluation(BaseModel):
    """Aggregated prompt quality analysis returned with optimization output."""

    evaluator_mode: str = "rule_embedding_judge"
    overall_score: int
    level: str
    summary: str
    evaluators: list[str]
    metrics: list[EvaluationMetric]
    extension_status: dict[str, str]
    semantic_findings: SemanticEvaluation | None = None
    judge_result: JudgeResult | None = None
    final_score: int | None = None
    final_level: str | None = None
    calibration_notes: list[str] = []


class OptimizeResponse(BaseModel):
    """Response body rendered by the frontend result panel.

    Attributes:
        mode: Canonical optimization mode resolved by the backend.
        model: Model label selected for this request. Uses ``Mock`` when the
            request is handled by the deterministic local fallback.
        task_type: Backend-internal task label used for display and optional
        model routing.
        optimized_prompt: Main optimized prompt shown and copied by the user.
        clarification: Confirmed and missing requirement details.
        full_text: Copy-ready combined text containing prompt and clarification.
        evaluation: Optional prompt quality analysis for display only.
    """

    mode: str
    model: str
    task_type: str
    optimized_prompt: str
    clarification: Clarification
    full_text: str
    evaluation: PromptEvaluation | None = None


class PromptSection(BaseModel):
    """One source section that contributes to the final chat messages."""

    name: str
    role: str
    source: str
    chars: int
    preview: str
    content: str


class PromptBuildResult(BaseModel):
    """Debug response describing how request input becomes final messages."""

    raw_prompt: str
    requested_mode: str
    resolved_mode: str
    task_type: str
    model: str
    selected_templates: dict[str, str]
    sections: list[PromptSection]
    messages: list[dict[str, str]]
    warnings: list[str]
