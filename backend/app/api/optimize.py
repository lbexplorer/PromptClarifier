from fastapi import APIRouter, HTTPException
from langsmith import traceable

from app.schemas.optimize_schema import (
    EvaluationRequest,
    IterationRequest,
    IterationResponse,
    OptimizeRequest,
    OptimizeResponse,
    PromptBuildResult,
    PromptEvaluation,
)
from app.services.llm_client import LLMClientError
from app.services.llm_client import build_prompt_result, select_model_label
from app.services.mode_detector import ManualModeDetector
from app.services.prompt_evaluation import evaluate_prompt
from app.services.prompt_iteration import iterate_prompt
from app.services.prompt_optimizer import optimize_prompt
from app.services.prompt_strategy import route_prompt_strategy
from app.services.requirement_parser import parse_requirement_fallback
from app.services.requirement_self_check import run_requirement_self_check
from app.observability.langsmith import build_langsmith_extra, summarize_iteration_input, summarize_iteration_response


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


@router.post("/evaluate", response_model=PromptEvaluation)
def evaluate(request: EvaluationRequest):
    """Analyze an optimized prompt without invoking the optimizer or LLM."""
    if not request.optimized_prompt.strip():
        raise HTTPException(status_code=400, detail="optimized_prompt cannot be empty")

    return evaluate_prompt(
        raw_prompt=request.raw_prompt,
        optimized_prompt=request.optimized_prompt,
        mode=request.mode,
        task_type=request.task_type,
        evaluator_mode=request.evaluator_mode,
    )


@router.post("/iterate", response_model=IterationResponse)
def iterate(request: IterationRequest):
    """Run one user-triggered iterative optimization pass."""
    if not request.raw_prompt.strip():
        raise HTTPException(status_code=400, detail="raw_prompt cannot be empty")
    if not request.previous_optimized_prompt.strip():
        raise HTTPException(status_code=400, detail="previous_optimized_prompt cannot be empty")

    try:
        langsmith_extra = build_langsmith_extra(
            OptimizeRequest(raw_prompt=request.raw_prompt, mode=request.mode),
            operation="iterate",
        )
        if langsmith_extra is None:
            return _iterate_traced(request)
        return _iterate_traced(request, langsmith_extra=langsmith_extra)
    except LLMClientError as exc:
        raise HTTPException(status_code=502, detail=f"LLM request failed: {exc}") from exc


@traceable(
    run_type="chain",
    name="PromptClarifier iterate",
    process_inputs=summarize_iteration_input,
    process_outputs=summarize_iteration_response,
)
def _iterate_traced(request: IterationRequest) -> IterationResponse:
    return iterate_prompt(request)


@router.post("/debug/messages", response_model=PromptBuildResult)
def debug_messages(request: OptimizeRequest):
    """Return prompt construction details without calling the model."""
    if not request.raw_prompt.strip():
        raise HTTPException(status_code=400, detail="raw_prompt cannot be empty")

    resolved_mode = ManualModeDetector().detect(request.raw_prompt, request.mode)
    parsed_requirement = parse_requirement_fallback(
        request.raw_prompt,
        resolved_mode.mode,
        resolved_mode.task_type,
    )
    strategy = route_prompt_strategy(
        raw_prompt=request.raw_prompt,
        requested_mode=request.mode,
        resolved_mode=resolved_mode.mode,
        task_type=resolved_mode.task_type,
        parsed_requirement=parsed_requirement,
    )
    parsed_requirement = parsed_requirement.model_copy(update={"task_type": strategy.task_type})
    model = select_model_label(strategy.task_type)
    result = build_prompt_result(
        raw_prompt=request.raw_prompt,
        requested_mode=request.mode,
        resolved_mode=strategy.mode,
        task_type=strategy.task_type,
        model=model,
        task_adapter=strategy.task_adapter,
        output_shape=strategy.output_shape,
        strategy_confidence=strategy.confidence,
        routing_reasons=strategy.reasons,
    )
    result.parsed_requirement = parsed_requirement
    result.self_check = run_requirement_self_check(request.raw_prompt, result.parsed_requirement)
    return result
