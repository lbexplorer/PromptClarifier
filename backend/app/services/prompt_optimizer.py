from app.schemas.optimize_schema import OptimizeRequest, OptimizeResponse
from app.services.llm_client import generate_llm_result, select_model_label
from app.services.mode_detector import ManualModeDetector


def optimize_prompt(request: OptimizeRequest) -> OptimizeResponse:
    """Build the complete optimization response for the API route.

    Args:
        request: Raw prompt and optimization mode submitted by the frontend.

    Returns:
        OptimizeResponse: Model or mock output plus clarification data and a
        copy-ready ``full_text`` field.

    Notes:
        This function owns response assembly only. Mode normalization, template
        selection, and model calling stay in dedicated services to keep behavior
        testable.
    """
    resolved_mode = ManualModeDetector().detect(request.raw_prompt, request.mode)
    optimized_prompt, clarification = generate_llm_result(
        request.raw_prompt,
        resolved_mode.mode,
        resolved_mode.task_type,
    )

    confirmed = "、".join(clarification.confirmed)
    missing = "、".join(clarification.missing)
    full_text = (
        "【优化后提示词】\n"
        f"{optimized_prompt}\n\n"
        "【需求澄清】\n"
        f"已明确：{confirmed}。\n"
        f"仍需补充：{missing}。"
    )

    return OptimizeResponse(
        mode=resolved_mode.mode,
        model=select_model_label(resolved_mode.task_type),
        task_type=resolved_mode.task_type,
        optimized_prompt=optimized_prompt,
        clarification=clarification,
        full_text=full_text,
    )
