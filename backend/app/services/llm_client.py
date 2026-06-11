import json
import os
from pathlib import Path
from urllib import error, request

from dotenv import load_dotenv

from app.schemas.optimize_schema import Clarification
from app.services.prompt_templates import load_mode_prompt, load_system_prompt, load_task_enhancer


BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"


class LLMClientError(Exception):
    """Error raised when a configured LLM provider cannot return valid output.

    Notes:
        The API layer converts this exception into HTTP 502. This avoids hiding
        real integration failures behind mock fallback behavior.
    """


def _load_env() -> None:
    """Load model configuration from project-level and backend-level env files.

    Notes:
        The project root ``.env`` is loaded first for local development. A
        backend-specific ``backend/.env`` can override or supplement it when the
        backend is run independently.
    """
    load_dotenv(PROJECT_ROOT / ".env")
    load_dotenv(BACKEND_DIR / ".env")


def _env_value(name: str, default: str = "") -> str:
    """Read a stripped environment value after loading local env files.

    Args:
        name: Environment variable name.
        default: Value returned when the variable is absent.

    Returns:
        str: Stripped configuration value.
    """
    _load_env()
    return os.getenv(name, default).strip()


def _env_float(name: str, default: float) -> float:
    """Read a numeric environment value as ``float``.

    Args:
        name: Environment variable name.
        default: Fallback numeric value.

    Returns:
        float: Parsed configuration value.

    Raises:
        LLMClientError: If the configured value is not numeric.
    """
    raw_value = _env_value(name, str(default))
    try:
        return float(raw_value)
    except ValueError as exc:
        raise LLMClientError(f"{name} must be a number.") from exc


def _env_int(name: str) -> int | None:
    """Read an optional integer environment value.

    Args:
        name: Environment variable name.

    Returns:
        int | None: Parsed integer, or ``None`` when unset.

    Raises:
        LLMClientError: If the configured value is present but not an integer.
    """
    raw_value = _env_value(name)
    if not raw_value:
        return None

    try:
        return int(raw_value)
    except ValueError as exc:
        raise LLMClientError(f"{name} must be an integer.") from exc


def generate_mock_result(raw_prompt: str, mode: str, task_type: str) -> tuple[str, Clarification]:
    """Generate a deterministic fallback optimization result.

    Args:
        raw_prompt: Original user requirement text.
        mode: Canonical optimization mode.
        task_type: Internal task type used to choose a mock response shape.

    Returns:
        tuple[str, Clarification]: Optimized prompt text and clarification data.

    Notes:
        Mock output is used only when the provider is explicitly ``mock`` or the
        real model is not configured. Configured provider failures are surfaced
        as errors instead of silently using this fallback.
    """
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


def generate_llm_result(raw_prompt: str, mode: str, task_type: str) -> tuple[str, Clarification]:
    """Generate an optimized prompt through mock or real model execution.

    Args:
        raw_prompt: Original user requirement text.
        mode: Canonical optimization mode used for prompt template selection.
        task_type: Internal task type used for optional model routing.

    Returns:
        tuple[str, Clarification]: Optimized prompt text and validated
        clarification fields.

    Raises:
        LLMClientError: If a configured provider returns an invalid response or
        the HTTP request fails.
    """
    provider = _env_value("LLM_PROVIDER", "mock").lower()
    api_key = _env_value("LLM_API_KEY")
    model = _select_model(task_type)

    if provider in {"", "mock"} or not api_key or not model:
        return generate_mock_result(raw_prompt, mode, task_type)

    payload = _post_chat_completion(raw_prompt, mode, task_type)
    optimized_prompt = str(payload.get("optimized_prompt", "")).strip()
    clarification_data = payload.get("clarification", {})
    confirmed = clarification_data.get("confirmed", [])
    missing = clarification_data.get("missing", [])

    if not optimized_prompt or not isinstance(confirmed, list) or not isinstance(missing, list):
        raise LLMClientError("LLM response does not match expected schema.")

    clarification = Clarification(
        confirmed=[str(item) for item in confirmed if str(item).strip()],
        missing=[str(item) for item in missing if str(item).strip()],
    )
    return optimized_prompt, clarification


def build_messages(raw_prompt: str, mode: str, task_type: str) -> list[dict[str, str]]:
    """Build OpenAI-compatible chat messages from prompt templates.

    Args:
        raw_prompt: Original user requirement text.
        mode: Canonical or legacy optimization mode used for mode-template
            routing.
        task_type: Internal task type used to append optional enhancer
            instructions.

    Returns:
        list[dict[str, str]]: Two chat messages: the global system prompt and a
        user prompt composed from the selected mode prompt, optional task
        enhancer, and a JSON context block.

    Notes:
        The real LLM path uses this function as the single message-building
        entry point. ``generate_mock_result`` remains a deterministic fallback
        and does not participate in prompt construction.
    """
    system_prompt = load_system_prompt().content
    mode_prompt = load_mode_prompt(mode).content
    task_enhancer = load_task_enhancer(task_type)
    task_enhancer_content = task_enhancer.content if task_enhancer else "无额外任务增强模板。"
    user_context = {
        "mode": mode,
        "task_type": task_type,
        "original_prompt": raw_prompt.strip(),
    }
    user_content = (
        "## Mode Prompt\n"
        f"{mode_prompt}\n\n"
        "## Task Enhancer\n"
        f"{task_enhancer_content}\n\n"
        "## User Context JSON\n"
        "```json\n"
        f"{json.dumps(user_context, ensure_ascii=False, indent=2)}\n"
        "```"
    )

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
    ]


def _post_chat_completion(raw_prompt: str, mode: str, task_type: str) -> dict:
    """Call an OpenAI-compatible chat completion endpoint and parse content.

    Args:
        raw_prompt: Original user requirement text.
        mode: Canonical optimization mode.
        task_type: Internal task type used for routing and prompt context.

    Returns:
        dict: Parsed JSON object from the assistant message content.

    Raises:
        LLMClientError: If the provider response is missing expected fields or
        the assistant content is not valid JSON.
    """
    base_url = _env_value("LLM_BASE_URL", DEFAULT_OPENAI_BASE_URL).rstrip("/")
    model = _select_model(task_type)
    endpoint = f"{base_url}/chat/completions"
    body = {
        "model": model,
        "messages": build_messages(raw_prompt, mode, task_type),
        "temperature": _env_float("LLM_TEMPERATURE", 0.3),
        "response_format": {"type": "json_object"},
    }
    max_tokens = _env_int("LLM_MAX_TOKENS")
    if max_tokens is not None:
        body["max_tokens"] = int(max_tokens)

    completion = _send_chat_completion_request(endpoint, body)
    try:
        content = completion["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMClientError("LLM response is missing message content.") from exc

    return _parse_json_content(content)


def _send_chat_completion_request(endpoint: str, body: dict) -> dict:
    """Send the HTTP request to the configured chat completion endpoint.

    Args:
        endpoint: Full provider URL ending in ``/chat/completions``.
        body: JSON-serializable OpenAI-compatible request body.

    Returns:
        dict: Decoded provider response JSON.

    Raises:
        LLMClientError: If the HTTP request fails or provider JSON is invalid.
    """
    api_key = _env_value("LLM_API_KEY")
    timeout = _env_float("LLM_TIMEOUT", 30)
    encoded_body = json.dumps(body, ensure_ascii=False).encode("utf-8")
    http_request = request.Request(
        endpoint,
        data=encoded_body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with request.urlopen(http_request, timeout=timeout) as response:
            response_body = response.read().decode("utf-8")
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise LLMClientError(f"LLM request failed with HTTP {exc.code}: {detail}") from exc
    except OSError as exc:
        raise LLMClientError(f"LLM request failed: {exc}") from exc

    try:
        return json.loads(response_body)
    except json.JSONDecodeError as exc:
        raise LLMClientError("LLM provider returned invalid JSON.") from exc


def _parse_json_content(content: str) -> dict:
    """Parse assistant message content as JSON.

    Args:
        content: Raw assistant message content. It may be plain JSON or wrapped
        in a markdown code fence.

    Returns:
        dict: Parsed model payload containing ``optimized_prompt`` and
        ``clarification``.

    Raises:
        LLMClientError: If the content cannot be decoded as JSON.
    """
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise LLMClientError("LLM message content is not valid JSON.") from exc


def _select_model(task_type: str) -> str:
    """Choose the model for a request.

    Args:
        task_type: Internal task type resolved before model execution.

    Returns:
        str: Default model or pro model name from environment configuration.

    Notes:
        Pro-model routing is opt-in to avoid unexpected cost increases for
        ordinary prompt optimization requests.
    """
    default_model = _env_value("LLM_MODEL")
    pro_model = _env_value("LLM_PRO_MODEL")
    routing_enabled = _env_value("ENABLE_PRO_MODEL_ROUTING", "false").lower() == "true"
    pro_task_types = {
        item.strip()
        for item in _env_value("PRO_MODEL_TASK_TYPES", "").split(",")
        if item.strip()
    }

    # 高成本模型只在显式开启且任务类型命中时使用，避免普通优化请求意外增加成本。
    if routing_enabled and pro_model and task_type in pro_task_types:
        return pro_model

    return default_model

