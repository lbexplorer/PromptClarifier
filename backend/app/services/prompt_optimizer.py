from app.schemas.optimize_schema import OptimizeRequest, OptimizeResponse
from app.services.llm_client import generate_mock_result
from app.services.task_classifier import classify_task


def optimize_prompt(request: OptimizeRequest) -> OptimizeResponse:
    task_type = classify_task(request.raw_prompt, request.mode)
    optimized_prompt, clarification = generate_mock_result(
        request.raw_prompt,
        request.mode,
        task_type,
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
        task_type=task_type,
        optimized_prompt=optimized_prompt,
        clarification=clarification,
        full_text=full_text,
    )
