from app.schemas.optimize_schema import Clarification


def generate_mock_result(raw_prompt: str, mode: str, task_type: str) -> tuple[str, Clarification]:
    """MVP 阶段使用 Mock 结果，后续在这里替换为真实模型调用。"""
    text = raw_prompt.strip()

    if mode == "structured" or task_type in {"structured_task", "engineering_task"}:
        optimized_prompt = (
            "任务目标：\n"
            f"请基于以下原始需求完成任务：{text}\n\n"
            "具体要求：\n"
            "1. 保留原始需求的核心意图，不补充用户未提供的具体信息。\n"
            "2. 将任务目标、约束和输出要求整理清楚。\n"
            "3. 如存在不确定信息，请在执行前列出需要确认的问题。\n\n"
            "输出要求：\n"
            "请输出清晰、可直接使用的结果，并说明关键处理思路。"
        )
    elif task_type == "document_task":
        optimized_prompt = (
            f"请根据以下需求处理文档：{text}。请尽量保持原有模板或文档的标题层级、字体样式、字号、"
            "行间距、段落间距、对齐方式和整体排版结构，不改动固定文字，并输出格式规范、可直接使用的文档结果。"
        )
    else:
        optimized_prompt = (
            f"请将以下需求整理为清晰、简洁、可执行的任务，并直接给出结果：{text}。"
            "请保留原意，避免过度扩写，并在信息不足时指出需要补充的内容。"
        )

    clarification = Clarification(
        confirmed=["原始需求内容", "优化模式", "需要输出优化后提示词"],
        missing=["期望输出风格", "是否有长度限制", "是否有特定使用场景"],
    )
    return optimized_prompt, clarification
