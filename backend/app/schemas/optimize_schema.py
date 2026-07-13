from pydantic import BaseModel, Field, field_validator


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


class HumanGuidanceOption(BaseModel):
    """One user-selectable guidance option for iterative optimization."""

    id: str
    label: str
    description: str
    source: str
    priority: str = "medium"
    recommended: bool = False


class HumanGuidanceAnswer(BaseModel):
    """User-selected guidance for resuming iterative optimization."""

    selected_options: list[str] = Field(default_factory=list)
    custom_feedback: str = ""
    skipped: bool = False


class HumanGuidanceResponse(BaseModel):
    """Human-in-the-loop guidance payload returned by /api/iterate."""

    required: bool = False
    reason: str = ""
    context_summary: str = ""
    options: list[HumanGuidanceOption] = Field(default_factory=list)
    free_text_enabled: bool = True


class IterationRequest(BaseModel):
    """Request body accepted by POST /api/iterate."""

    raw_prompt: str = Field(..., description="用户输入的原始需求")
    previous_optimized_prompt: str = Field(..., description="上一版优化后提示词")
    mode: str = Field("basic", description="上一版提示词对应的优化模式")
    task_type: str = Field("simple_task", description="上一版提示词对应的任务类型")
    version: int = Field(1, description="上一版版本号")
    user_feedback: str = Field("", description="用户对上一版的补充反馈或下一轮关注点")
    evaluator_mode: str = Field("rule_embedding_judge", description="迭代链路使用的评估器组合模式")
    evaluation: "PromptEvaluation | None" = Field(None, description="用户已生成的上一版分析结果，可复用")
    previous_quality_gate: "QualityGateResult | None" = Field(None, description="上一轮迭代质量门控结果，可用于生成 HITL 引导")
    candidate_count: int = Field(3, description="本轮迭代候选数量，后端限制为 1..3")
    guidance_answer: HumanGuidanceAnswer | None = Field(None, description="用户对 Human Guidance 的选择和补充")

    @field_validator("candidate_count")
    @classmethod
    def clamp_candidate_count(cls, value: int) -> int:
        return min(3, max(1, int(value or 1)))


class Clarification(BaseModel):
    """Clarification summary returned with every optimized prompt.

    Attributes:
        confirmed: Information already clear enough to execute.
        missing: Information that should be supplied to improve result quality.
    """

    confirmed: list[str]
    missing: list[str]


class ParsedRequirement(BaseModel):
    """Structured requirement extracted before prompt generation."""

    intent: str = ""
    task_type: str = "simple_task"
    key_facts: list[dict[str, str]] = Field(default_factory=list)
    actions: list[dict[str, str]] = Field(default_factory=list)
    constraints: list[dict[str, str]] = Field(default_factory=list)
    outputs: list[str] = Field(default_factory=list)
    variables: list[dict[str, str]] = Field(default_factory=list)
    missing: list[dict[str, str]] = Field(default_factory=list)
    summary: str = ""
    required_actions: list[str] = Field(default_factory=list)
    missing_info: list[str] = Field(default_factory=list)
    file_paths: list[str] = Field(default_factory=list)
    source_terms: list[str] = Field(default_factory=list)
    original_sentences: list[str] = Field(default_factory=list)


class SelfCheckItem(BaseModel):
    """One required item checked against the optimized prompt."""

    source: str
    value: str
    reason: str
    severity: str = "warning"


class SelfCheckResult(BaseModel):
    """Local rule-based coverage check for parser requirements."""

    passed: bool = True
    checked_items: list[SelfCheckItem] = Field(default_factory=list)
    missing_items: list[SelfCheckItem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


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


class IterationDecision(BaseModel):
    """Decision summary for one refinement pass."""

    should_refine: bool
    reasons: list[str] = Field(default_factory=list)
    stopping_reason: str | None = None


class QualityGateResult(BaseModel):
    """Quality gate comparison result for one iteration candidate."""

    status: str
    previous_score: int
    candidate_score: int
    score_delta: int
    previous_missing_count: int
    candidate_missing_count: int
    risk_change: str
    reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    blocking_issues: list[str] = Field(default_factory=list)


class IterationCandidate(BaseModel):
    """One generated candidate in an iterative optimization pass."""

    candidate_id: str
    strategy: str
    optimized_prompt: str
    clarification: Clarification
    evaluation: PromptEvaluation
    self_check: SelfCheckResult
    quality_gate: QualityGateResult
    selected: bool = False
    status: str = "generated"
    error: str | None = None


class IterationResponse(BaseModel):
    """Response body returned by the iterative optimization endpoint."""

    status: str = "completed"
    mode: str
    model: str
    task_type: str
    version: int
    previous_version: int
    active_version: int
    candidate_version: int
    optimized_prompt: str
    clarification: Clarification
    full_text: str
    evaluation: PromptEvaluation
    previous_evaluation: PromptEvaluation
    parsed_requirement: ParsedRequirement
    self_check: SelfCheckResult
    previous_self_check: SelfCheckResult
    refinement_instruction: str
    decision: IterationDecision
    quality_gate: QualityGateResult
    candidates: list[IterationCandidate] = Field(default_factory=list)
    selected_candidate_id: str | None = None
    guidance: HumanGuidanceResponse | None = None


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
    task_adapter: str = ""
    output_shape: str = ""
    strategy_confidence: float | None = None
    routing_reasons: list[str] = Field(default_factory=list)
    model: str
    selected_templates: dict[str, str]
    sections: list[PromptSection]
    messages: list[dict[str, str]]
    warnings: list[str]
    parsed_requirement: ParsedRequirement | None = None
    self_check: SelfCheckResult | None = None
