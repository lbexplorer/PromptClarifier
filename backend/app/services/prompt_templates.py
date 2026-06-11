import logging
from dataclasses import dataclass
from pathlib import Path


logger = logging.getLogger(__name__)

PROMPT_DIR = Path(__file__).resolve().parents[1] / "prompts"
SYSTEM_TEMPLATE = "system_prompt.md"
FALLBACK_MODE_TEMPLATE = "basic_clarify.md"
MODE_TEMPLATE_BY_MODE = {
    "auto": FALLBACK_MODE_TEMPLATE,
    "basic": FALLBACK_MODE_TEMPLATE,
    "concise": FALLBACK_MODE_TEMPLATE,
    "professional": "professional_rewrite.md",
    "structured": "professional_rewrite.md",
    "planning": "step_planning.md",
}
TASK_ENHANCER_BY_TASK_TYPE = {
    "engineering_task": "engineering_task.md",
    "document_task": "document_task.md",
}


@dataclass(frozen=True)
class PromptTemplate:
    """Prompt template loaded from the markdown template directory.

    Attributes:
        name: Template filename selected after mode resolution or fallback.
        content: UTF-8 markdown content used in the model messages.
    """

    name: str
    content: str


def _read_template(template_name: str) -> PromptTemplate:
    """Read a prompt template by filename.

    Args:
        template_name: Markdown filename under ``backend/app/prompts``.

    Returns:
        PromptTemplate: Template metadata and stripped UTF-8 content.

    Raises:
        FileNotFoundError: If the requested template is absent.
    """
    path = PROMPT_DIR / template_name
    return PromptTemplate(name=template_name, content=path.read_text(encoding="utf-8").strip())


def load_system_prompt() -> PromptTemplate:
    """Load the global system prompt for real LLM calls.

    Returns:
        PromptTemplate: ``system_prompt.md`` content used as the system role.
    """
    return _read_template(SYSTEM_TEMPLATE)


def load_mode_prompt(mode: str) -> PromptTemplate:
    """Load the optimization-mode template used in the user message.

    Args:
        mode: Canonical or legacy optimization mode such as ``basic`` or
            ``concise``.

    Returns:
        PromptTemplate: Selected template content. Missing templates fall back
        to ``basic_clarify.md``.

    Notes:
        Missing templates are logged at warning and error levels on purpose so
        local verification can quickly identify template mapping mistakes.
    """
    normalized_mode = (mode or "auto").strip().lower() or "auto"
    requested_name = MODE_TEMPLATE_BY_MODE.get(normalized_mode)

    # 未列入新路由的旧 mode 不再直接读取旧模板文件；工程/文档等差异通过
    # task enhancer 追加，主模式模板保持在当前三种优化方式内。
    if requested_name is None:
        requested_name = f"{normalized_mode}_mode.md"
        logger.warning(
            "Warning: Template %s not found, falling back to %s",
            requested_name,
            FALLBACK_MODE_TEMPLATE,
        )
        logger.error(
            "Error: Template %s is missing, using fallback %s",
            requested_name,
            FALLBACK_MODE_TEMPLATE,
        )
        return _read_template(FALLBACK_MODE_TEMPLATE)

    try:
        return _read_template(requested_name)
    except FileNotFoundError:
        logger.warning(
            "Warning: Template %s not found, falling back to %s",
            requested_name,
            FALLBACK_MODE_TEMPLATE,
        )
        logger.error(
            "Error: Template %s is missing, using fallback %s",
            requested_name,
            FALLBACK_MODE_TEMPLATE,
        )
        return _read_template(FALLBACK_MODE_TEMPLATE)


def load_task_enhancer(task_type: str) -> PromptTemplate | None:
    """Load an optional task-specific enhancer template.

    Args:
        task_type: Internal task type resolved by the mode detector or
            classifier.

    Returns:
        PromptTemplate | None: Enhancer content for supported task types, or
        ``None`` when no enhancer should be appended.

    Notes:
        Enhancer templates are additive. Missing enhancer files are logged but
        do not fall back to a mode template, because an absent enhancer should
        not change the main optimization behavior.
    """
    normalized_task_type = (task_type or "").strip().lower()
    template_name = TASK_ENHANCER_BY_TASK_TYPE.get(normalized_task_type)
    if not template_name:
        return None

    try:
        return _read_template(template_name)
    except FileNotFoundError:
        logger.warning("Warning: Task enhancer %s not found, skipping enhancer", template_name)
        logger.error("Error: Task enhancer %s is missing, continuing without enhancer", template_name)
        return None


def load_prompt_template(mode: str) -> PromptTemplate:
    """Compatibility wrapper for existing callers that load mode templates.

    Args:
        mode: Canonical or legacy optimization mode.

    Returns:
        PromptTemplate: Mode prompt selected through the new template router.
    """
    return load_mode_prompt(mode)
