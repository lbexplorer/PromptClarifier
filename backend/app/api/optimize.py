from fastapi import APIRouter, HTTPException

from app.schemas.optimize_schema import OptimizeRequest, OptimizeResponse
from app.services.llm_client import LLMClientError
from app.services.prompt_optimizer import optimize_prompt


router = APIRouter(prefix="/api", tags=["optimize"])


@router.post("/optimize", response_model=OptimizeResponse)
def optimize(request: OptimizeRequest):
    """Optimize a raw user prompt through the service layer.

    Args:
        request: User input and selected optimization mode from the frontend.

    Returns:
        OptimizeResponse: Optimized prompt, clarification data, and copy-ready
        full text for the UI.

    Raises:
        HTTPException: 400 when the input is empty; 502 when a configured model
        provider fails so the frontend does not mistake the failure for success.
    """
    if not request.raw_prompt.strip():
        raise HTTPException(status_code=400, detail="raw_prompt cannot be empty")

    try:
        return optimize_prompt(request)
    except LLMClientError as exc:
        raise HTTPException(status_code=502, detail=f"LLM request failed: {exc}") from exc
