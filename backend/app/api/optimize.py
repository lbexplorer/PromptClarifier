import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.schemas.optimize_schema import (
    EvaluationRequest,
    IterationRequest,
    IterationResponse,
    OptimizeRequest,
    OptimizeResponse,
    PromptBuildResult,
    PromptEvaluation,
)
from app.services.llm_client import LLMClientError, generate_llm_result_stream
from app.services.llm_client import build_prompt_result, select_model_label
from app.services.mode_detector import ManualModeDetector
from app.services.prompt_evaluation import evaluate_prompt
from app.services.prompt_iteration import iterate_prompt
from app.services.prompt_optimizer import optimize_prompt
from app.services.requirement_parser import format_generation_input_with_requirement, parse_requirement, parse_requirement_fallback
from app.services.requirement_self_check import run_requirement_self_check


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


@router.post("/optimize/stream")
def optimize_stream(request: OptimizeRequest):
    """Stream prompt optimization tokens as NDJSON events."""
    if not request.raw_prompt.strip():
        raise HTTPException(status_code=400, detail="raw_prompt cannot be empty")

    def line_iterator():
        try:
            for event in stream_optimize_events(request):
                yield f"{json.dumps(event, ensure_ascii=False)}\n"
        except LLMClientError as exc:
            yield f"{json.dumps({'type': 'error', 'detail': f'LLM request failed: {exc}'}, ensure_ascii=False)}\n"

    return StreamingResponse(line_iterator(), media_type="application/x-ndjson")


def stream_optimize_events(request: OptimizeRequest):
    """Yield structured stream events while preserving the final response shape."""
    resolved_mode = ManualModeDetector().detect(request.raw_prompt, request.mode)
    model = select_model_label(resolved_mode.task_type)
    yield {
        "type": "meta",
        "mode": resolved_mode.mode,
        "model": model,
        "task_type": resolved_mode.task_type,
    }

    parsed_requirement = parse_requirement(
        request.raw_prompt,
        resolved_mode.mode,
        resolved_mode.task_type,
    )
    generation_input = format_generation_input_with_requirement(request.raw_prompt, parsed_requirement)

    optimized_prompt = ""
    clarification = None
    for event in generate_llm_result_stream(generation_input, resolved_mode.mode, resolved_mode.task_type):
        if event["type"] == "token":
            optimized_prompt += event["text"]
            yield event
        elif event["type"] == "final":
            optimized_prompt = event["optimized_prompt"]
            clarification = event["clarification"]

    if clarification is None:
        raise LLMClientError("LLM stream ended without a final payload.")

    self_check = run_requirement_self_check(optimized_prompt, parsed_requirement)
    confirmed = "、".join(clarification.confirmed)
    missing = "、".join(clarification.missing)
    full_text = (
        "【优化后提示词】\n"
        f"{optimized_prompt}\n\n"
        "【需求澄清】\n"
        f"已明确：{confirmed}。\n"
        f"仍需补充：{missing}。"
    )
    response = OptimizeResponse(
        mode=resolved_mode.mode,
        model=model,
        task_type=resolved_mode.task_type,
        optimized_prompt=optimized_prompt,
        clarification=clarification,
        full_text=full_text,
    )
    yield {
        "type": "done",
        "response": response.model_dump(mode="json"),
        "self_check": self_check.model_dump(mode="json"),
    }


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
        return iterate_prompt(request)
    except LLMClientError as exc:
        raise HTTPException(status_code=502, detail=f"LLM request failed: {exc}") from exc


@router.post("/debug/messages", response_model=PromptBuildResult)
def debug_messages(request: OptimizeRequest):
    """Return prompt construction details without calling the model."""
    if not request.raw_prompt.strip():
        raise HTTPException(status_code=400, detail="raw_prompt cannot be empty")

    resolved_mode = ManualModeDetector().detect(request.raw_prompt, request.mode)
    model = select_model_label(resolved_mode.task_type)
    result = build_prompt_result(
        raw_prompt=request.raw_prompt,
        requested_mode=request.mode,
        resolved_mode=resolved_mode.mode,
        task_type=resolved_mode.task_type,
        model=model,
    )
    result.parsed_requirement = parse_requirement_fallback(
        request.raw_prompt,
        resolved_mode.mode,
        resolved_mode.task_type,
    )
    result.self_check = run_requirement_self_check(request.raw_prompt, result.parsed_requirement)
    return result
