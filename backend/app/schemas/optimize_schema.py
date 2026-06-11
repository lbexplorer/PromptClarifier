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
        task_type: Backend-internal task label used for model routing and future
        template enhancement.
        optimized_prompt: Main optimized prompt shown and copied by the user.
        clarification: Confirmed and missing requirement details.
        full_text: Copy-ready combined text containing prompt and clarification.
    """

    task_type: str
    optimized_prompt: str
    clarification: Clarification
    full_text: str
