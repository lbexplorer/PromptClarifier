ENGINEERING_SIGNALS = ("代码", "项目", "运行", "报错", "终端", "验证", "测试", "接口", "前端", "后端", "Codex")
DOCUMENT_SIGNALS = ("模板", "Word", "word", "doc", "docx", "DOC", "DOCX", "PDF", "pdf", "格式", "字体", "字号", "行间距", "排版")
STRUCTURED_SIGNALS = ("角色", "任务", "目标", "背景", "要求", "限制", "输入", "输出", "步骤", "流程", "交付物", "必须", "严格")


def classify_task(raw_prompt: str, mode: str = "auto") -> str:
    """Classify a prompt with lightweight keyword rules.

    Args:
        raw_prompt: User-entered requirement text.
        mode: Optional legacy mode hint. ``concise`` and ``structured`` still
        map directly for backward compatibility.

    Returns:
        str: Internal task type such as ``simple_task``, ``document_task``, or
        ``engineering_task``.

    Notes:
        This is intentionally not a machine-learning classifier. It exists only
        to preserve internal enhancement hooks while the frontend exposes simple
        optimization-style choices.
    """
    text = raw_prompt.strip()

    if mode == "concise":
        return "simple_task"
    if mode == "structured":
        return "structured_task"

    if any(signal in text for signal in ENGINEERING_SIGNALS):
        return "engineering_task"
    if any(signal in text for signal in DOCUMENT_SIGNALS):
        return "document_task"
    if any(signal in text for signal in STRUCTURED_SIGNALS):
        return "structured_task"
    if text.endswith(("？", "?")):
        return "question"
    return "simple_task"
