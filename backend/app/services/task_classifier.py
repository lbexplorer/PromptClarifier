ENGINEERING_SIGNALS = ("代码", "项目", "运行", "报错", "终端", "验证", "测试", "接口", "前端", "后端", "Codex")
DOCUMENT_SIGNALS = ("模板", "Word", "word", "doc", "docx", "DOC", "DOCX", "PDF", "pdf", "格式", "字体", "字号", "行间距", "排版")
STRUCTURED_SIGNALS = ("角色", "任务", "目标", "背景", "要求", "限制", "输入", "输出", "步骤", "流程", "交付物", "必须", "严格")


def classify_task(raw_prompt: str, mode: str = "auto") -> str:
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
