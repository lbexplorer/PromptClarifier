import json
import os
from pathlib import Path
from urllib import error, request

from dotenv import load_dotenv

from app.schemas.optimize_schema import Clarification, PromptBuildResult, PromptSection
from app.services.prompt_templates import load_mode_prompt, load_system_prompt, load_user_runtime_prompt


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
        task_type: Internal task type kept for response compatibility and
            optional model routing.

    Returns:
        tuple[str, Clarification]: Optimized prompt text and clarification data.

    Notes:
        Mock output is used only when the provider is explicitly ``mock`` or the
        real model is not configured. Configured provider failures are surfaced
        as errors instead of silently using this fallback.
    """
    text = raw_prompt.strip()

    if mode in {"professional", "structured"}:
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
    elif mode == "planning":
        optimized_prompt = (
            f"请将以下需求拆解为可执行计划：{text}。\n\n"
            "请按阶段列出关键步骤、每一步的交付物和验收标准，并标出执行前仍需确认的信息。"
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


def generate_llm_result_stream(raw_prompt: str, mode: str, task_type: str):
    """Generate an optimized prompt as token events plus a final payload.

    The non-streaming API remains the compatibility path. This generator uses
    the same prompt contract and final schema, but emits `optimized_prompt`
    deltas as soon as they can be extracted from the streamed JSON response.
    """
    provider = _env_value("LLM_PROVIDER", "mock").lower()
    api_key = _env_value("LLM_API_KEY")
    model = _select_model(task_type)

    if provider in {"", "mock"} or not api_key or not model:
        optimized_prompt, clarification = generate_mock_result(raw_prompt, mode, task_type)
        for chunk in _chunk_text(optimized_prompt):
            yield {"type": "token", "text": chunk}
        yield {
            "type": "final",
            "optimized_prompt": optimized_prompt,
            "clarification": clarification,
        }
        return

    content_parts: list[str] = []
    extractor = _OptimizedPromptStreamExtractor()
    for delta in _post_chat_completion_stream(raw_prompt, mode, task_type):
        content_parts.append(delta)
        optimized_delta = extractor.feed(delta)
        if optimized_delta:
            yield {"type": "token", "text": optimized_delta}

    payload = _parse_json_content("".join(content_parts))
    optimized_prompt = str(payload.get("optimized_prompt", "")).strip()
    clarification_data = payload.get("clarification", {})
    confirmed = clarification_data.get("confirmed", [])
    missing = clarification_data.get("missing", [])

    if not optimized_prompt or not isinstance(confirmed, list) or not isinstance(missing, list):
        raise LLMClientError("LLM response does not match expected schema.")

    # If the incremental extractor missed escaped or delayed content, send the
    # remaining suffix so the visible stream converges before the final event.
    if optimized_prompt.startswith(extractor.emitted_text):
        remaining = optimized_prompt[len(extractor.emitted_text) :]
        if remaining:
            yield {"type": "token", "text": remaining}

    clarification = Clarification(
        confirmed=[str(item) for item in confirmed if str(item).strip()],
        missing=[str(item) for item in missing if str(item).strip()],
    )
    yield {
        "type": "final",
        "optimized_prompt": optimized_prompt,
        "clarification": clarification,
    }


def select_model_label(task_type: str) -> str:
    """Return the user-facing model label selected for a request.

    Args:
        task_type: Internal task type resolved before model execution.

    Returns:
        str: Configured model name, or ``Mock`` when the request will use the
        local deterministic fallback.
    """
    provider = _env_value("LLM_PROVIDER", "mock").lower()
    api_key = _env_value("LLM_API_KEY")
    model = _select_model(task_type)

    if provider in {"", "mock"} or not api_key or not model:
        return "Mock"

    return model


def build_prompt_result(
    raw_prompt: str,
    requested_mode: str,
    resolved_mode: str,
    task_type: str,
    model: str,
) -> PromptBuildResult:
    """Build chat messages and expose each prompt section for debugging.

    Args:
        raw_prompt: Original user requirement text.
        requested_mode: Raw mode value submitted by the frontend.
        resolved_mode: Canonical mode selected by backend routing.
        task_type: Internal task type used for display and model routing.
        model: User-facing model label selected for this request.

    Returns:
        PromptBuildResult: Full prompt construction trace without model output.
    """
    system_template = load_system_prompt()
    mode_template = load_mode_prompt(resolved_mode)
    user_runtime_template = load_user_runtime_prompt()
    normalized_prompt = raw_prompt.strip()
    runtime_context = {
        "mode": resolved_mode,
        "task_type": task_type,
    }
    context_json = "```json\n" f"{json.dumps(runtime_context, ensure_ascii=False, indent=2)}\n" "```"

    sections = [
        _make_prompt_section(
            name="Global System Prompt",
            role="system",
            source=system_template.name,
            content=system_template.content,
        ),
        _make_prompt_section(
            name="Optimization Background Prompt",
            role="system",
            source=mode_template.name,
            content=mode_template.content,
        ),
        _make_prompt_section(
            name="Runtime Instructions",
            role="user",
            source=user_runtime_template.name,
            content=user_runtime_template.content,
        ),
        _make_prompt_section(
            name="Original Prompt",
            role="user",
            source="request.raw_prompt",
            content=normalized_prompt,
        ),
        _make_prompt_section(
            name="Runtime Context JSON",
            role="user",
            source="runtime.context",
            content=context_json,
        ),
    ]

    system_content = _join_prompt_sections(
        *[(section.name, section.content) for section in sections if section.role == "system"]
    )
    user_content = _join_prompt_sections(
        *[(section.name, section.content) for section in sections if section.role == "user"]
    )

    return PromptBuildResult(
        raw_prompt=normalized_prompt,
        requested_mode=(requested_mode or "auto").strip().lower() or "auto",
        resolved_mode=resolved_mode,
        task_type=task_type,
        model=model,
        selected_templates={
            "global_system": system_template.name,
            "mode_system": mode_template.name,
            "user_runtime": user_runtime_template.name,
        },
        sections=sections,
        messages=[
            {"role": "system", "content": system_content},
            {"role": "user", "content": user_content},
        ],
        warnings=_build_prompt_warnings(
            raw_prompt=normalized_prompt,
            requested_mode=requested_mode,
            resolved_mode=resolved_mode,
            task_type=task_type,
        ),
    )


def build_messages(raw_prompt: str, mode: str, task_type: str) -> list[dict[str, str]]:
    """Build OpenAI-compatible chat messages from layered prompt sections.

    Args:
        raw_prompt: Original user requirement text.
        mode: Canonical or legacy optimization mode used for mode-system
            routing.
        task_type: Internal task type included in context for response
            compatibility and optional model routing.

    Returns:
        list[dict[str, str]]: Two chat messages. The system message contains
        global and mode-specific instructions. The user message contains brief
        runtime instructions, the original prompt, and lightweight context.

    Notes:
        The real LLM path uses this function as the single message-building
        entry point. ``generate_mock_result`` remains a deterministic fallback
        and does not participate in prompt construction.
    """
    return build_prompt_result(
        raw_prompt=raw_prompt,
        requested_mode=mode,
        resolved_mode=mode,
        task_type=task_type,
        model=select_model_label(task_type),
    ).messages


def _make_prompt_section(name: str, role: str, source: str, content: str) -> PromptSection:
    """Create a debug section with stable metadata for display."""
    stripped_content = content.strip()
    preview = " ".join(stripped_content.split())
    if len(preview) > 120:
        preview = f"{preview[:120]}..."

    return PromptSection(
        name=name,
        role=role,
        source=source,
        chars=len(stripped_content),
        preview=preview,
        content=stripped_content,
    )


def _build_prompt_warnings(raw_prompt: str, requested_mode: str, resolved_mode: str, task_type: str) -> list[str]:
    """Generate human-readable routing warnings for the debug endpoint."""
    raw_mode = (requested_mode or "auto").strip().lower() or "auto"
    mode_aliases = {
        "concise": "basic",
        "structured": "professional",
        "codex": "professional",
        "document": "professional",
    }
    warnings = []

    if raw_mode == "auto" and resolved_mode != "auto":
        warnings.append(f"requested_mode auto 已解析为 {resolved_mode}")
    if raw_mode in mode_aliases:
        warnings.append(f"requested_mode alias {raw_mode} 已解析为 {resolved_mode}")
    if raw_mode in {"basic", "professional", "planning"}:
        warnings.append("手动 mode 不会重新根据原始输入选择 mode")
    if task_type == "simple_task":
        warnings.append("simple_task 不触发复杂任务模型路由")
    if _looks_like_document_without_body(raw_prompt):
        warnings.append("输入疑似报告/文档内容但未提供具体正文")
    if _looks_like_git_task(raw_prompt) and task_type != "engineering_task":
        warnings.append("输入疑似 git/提交/分支任务但未识别为 engineering_task")

    return warnings


def _looks_like_document_without_body(raw_prompt: str) -> bool:
    text = raw_prompt.strip()
    document_signals = ("报告", "文档", "正文", "内容", "材料", "说明书")
    body_markers = ("正文：", "原文：", "内容如下", "```", "\n\n")
    return any(signal in text for signal in document_signals) and not any(marker in text for marker in body_markers)


def _looks_like_git_task(raw_prompt: str) -> bool:
    git_signals = ("git", "Git", "提交", "分支", "merge", "合并", "main", "commit", "branch")
    return any(signal in raw_prompt for signal in git_signals)


def _join_prompt_sections(*sections: tuple[str, str]) -> str:
    """Join non-empty prompt sections with stable markdown headings.

    Args:
        sections: Pairs of section title and markdown/text content.

    Returns:
        str: Markdown sections separated by blank lines.
    """
    rendered_sections = []
    for title, content in sections:
        stripped_content = content.strip()
        if not stripped_content:
            continue

        rendered_sections.append(f"## {title}\n{stripped_content}")

    return "\n\n".join(rendered_sections)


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


def _post_chat_completion_stream(raw_prompt: str, mode: str, task_type: str):
    """Call a streaming OpenAI-compatible chat completion endpoint."""
    base_url = _env_value("LLM_BASE_URL", DEFAULT_OPENAI_BASE_URL).rstrip("/")
    model = _select_model(task_type)
    endpoint = f"{base_url}/chat/completions"
    body = {
        "model": model,
        "messages": build_messages(raw_prompt, mode, task_type),
        "temperature": _env_float("LLM_TEMPERATURE", 0.3),
        "response_format": {"type": "json_object"},
        "stream": True,
    }
    max_tokens = _env_int("LLM_MAX_TOKENS")
    if max_tokens is not None:
        body["max_tokens"] = int(max_tokens)

    yield from _send_chat_completion_stream_request(endpoint, body)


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


def _send_chat_completion_stream_request(endpoint: str, body: dict):
    """Yield text deltas from an OpenAI-compatible SSE response."""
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
            while True:
                raw_line = response.readline()
                if not raw_line:
                    break

                line = raw_line.decode("utf-8", errors="ignore").strip()
                if not line or line.startswith(":") or not line.startswith("data:"):
                    continue

                data = line.removeprefix("data:").strip()
                if data == "[DONE]":
                    break

                try:
                    payload = json.loads(data)
                except json.JSONDecodeError as exc:
                    raise LLMClientError("LLM provider returned invalid stream JSON.") from exc

                delta = payload.get("choices", [{}])[0].get("delta", {})
                content = delta.get("content") or ""
                if content:
                    yield str(content)
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise LLMClientError(f"LLM request failed with HTTP {exc.code}: {detail}") from exc
    except OSError as exc:
        raise LLMClientError(f"LLM request failed: {exc}") from exc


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


def _chunk_text(text: str, size: int = 12):
    for index in range(0, len(text), size):
        yield text[index : index + size]


class _OptimizedPromptStreamExtractor:
    """Best-effort incremental extractor for the JSON `optimized_prompt` value."""

    key = '"optimized_prompt"'

    def __init__(self) -> None:
        self.raw_text = ""
        self.value_start: int | None = None
        self.emitted_text = ""

    def feed(self, chunk: str) -> str:
        self.raw_text += chunk
        if self.value_start is None:
            self.value_start = self._find_value_start()
            if self.value_start is None:
                return ""

        decoded, _complete = _decode_json_string_prefix(self.raw_text, self.value_start)
        if len(decoded) <= len(self.emitted_text):
            return ""

        delta = decoded[len(self.emitted_text) :]
        self.emitted_text = decoded
        return delta

    def _find_value_start(self) -> int | None:
        key_index = self.raw_text.find(self.key)
        if key_index < 0:
            return None

        colon_index = self.raw_text.find(":", key_index + len(self.key))
        if colon_index < 0:
            return None

        index = colon_index + 1
        while index < len(self.raw_text) and self.raw_text[index].isspace():
            index += 1

        if index >= len(self.raw_text) or self.raw_text[index] != '"':
            return None

        return index + 1


def _decode_json_string_prefix(text: str, start: int) -> tuple[str, bool]:
    result: list[str] = []
    index = start
    escaped = False

    while index < len(text):
        char = text[index]
        if escaped:
            if char == "u":
                hex_part = text[index + 1 : index + 5]
                if len(hex_part) < 4:
                    break
                try:
                    result.append(chr(int(hex_part, 16)))
                except ValueError:
                    result.append(f"\\u{hex_part}")
                index += 5
                escaped = False
                continue

            result.append(
                {
                    '"': '"',
                    "\\": "\\",
                    "/": "/",
                    "b": "\b",
                    "f": "\f",
                    "n": "\n",
                    "r": "\r",
                    "t": "\t",
                }.get(char, char)
            )
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == '"':
            return "".join(result), True
        else:
            result.append(char)
        index += 1

    return "".join(result), False

