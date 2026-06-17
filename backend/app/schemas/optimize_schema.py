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


class Clarification(BaseModel):
    """Clarification summary returned with every optimized prompt.

    Attributes:
        confirmed: Information already clear enough to execute.
        missing: Information that should be supplied to improve result quality.
    """

    confirmed: list[str]
    missing: list[str]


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
    """

    mode: str
    model: str
    task_type: str
    optimized_prompt: str
    clarification: Clarification
    full_text: str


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
