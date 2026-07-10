import logging
from dataclasses import dataclass
from pathlib import Path


logger = logging.getLogger(__name__)

PROMPT_DIR = Path(__file__).resolve().parents[1] / "prompts"
SYSTEM_TEMPLATE = "system_prompt.md"
USER_RUNTIME_TEMPLATE = "user/runtime_instructions.md"
FALLBACK_MODE_TEMPLATE = "modes/basic/system.md"
MODE_TEMPLATE_BY_MODE = {
    "auto": FALLBACK_MODE_TEMPLATE,
    "basic": FALLBACK_MODE_TEMPLATE,
    "concise": FALLBACK_MODE_TEMPLATE,
    "professional": "modes/professional/system.md",
    "structured": "modes/professional/system.md",
    "codex": "modes/professional/system.md",
    "document": "modes/professional/system.md",
    "planning": "modes/planning/system.md",
}
TASK_ADAPTER_TEMPLATE_BY_NAME = {
    "engineering_analysis": "tasks/engineering_analysis.md",
    "engineering_implementation": "tasks/engineering_implementation.md",
    "document_task": "tasks/document_task.md",
    "general_structured": "tasks/general_structured.md",
}


@dataclass(frozen=True)
class PromptTemplate:
    """Prompt template loaded from the markdown template directory.

    Attributes:
        name: Template path selected after mode resolution or fallback.
        content: UTF-8 markdown content used in the model messages.
    """

    name: str
    content: str


def _read_template(template_name: str) -> PromptTemplate:
    """Read a prompt template by filename.

    Args:
        template_name: Markdown path under ``backend/app/prompts``.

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


def load_user_runtime_prompt() -> PromptTemplate:
    """Load user-role runtime instructions for real LLM calls.

    Returns:
        PromptTemplate: ``user/runtime_instructions.md`` content used in the
        user message before the original prompt.
    """
    return _read_template(USER_RUNTIME_TEMPLATE)


def load_mode_prompt(mode: str) -> PromptTemplate:
    """Load the optimization-mode system prompt.

    Args:
        mode: Canonical or legacy optimization mode such as ``basic`` or
            ``concise``.

    Returns:
        PromptTemplate: Selected template content. Missing templates fall back
        to ``modes/basic/system.md``.

    Notes:
        Missing templates are logged at warning and error levels on purpose so
        local verification can quickly identify template mapping mistakes.
    """
    normalized_mode = (mode or "auto").strip().lower() or "auto"
    requested_name = MODE_TEMPLATE_BY_MODE.get(normalized_mode)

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


def load_task_adapter_prompt(task_adapter: str) -> PromptTemplate | None:
    """Load an optional task-adapter prompt fragment.

    Args:
        task_adapter: Adapter selected by ``PromptStrategyRouter``.

    Returns:
        PromptTemplate | None: Adapter template, or ``None`` when no adapter is
        selected or the adapter is unknown.
    """
    normalized_adapter = (task_adapter or "").strip().lower()
    if not normalized_adapter:
        return None

    template_name = TASK_ADAPTER_TEMPLATE_BY_NAME.get(normalized_adapter)
    if template_name is None:
        logger.warning("Warning: Task adapter %s is not mapped; skipping adapter prompt", normalized_adapter)
        return None

    try:
        return _read_template(template_name)
    except FileNotFoundError:
        logger.warning("Warning: Task adapter template %s not found; skipping adapter prompt", template_name)
        return None


def load_prompt_template(mode: str) -> PromptTemplate:
    """Compatibility wrapper for existing callers that load mode templates.

    Args:
        mode: Canonical or legacy optimization mode.

    Returns:
        PromptTemplate: Mode prompt selected through the new template router.
    """
    return load_mode_prompt(mode)
