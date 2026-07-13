import json
import os
from pathlib import Path
from urllib import error, request

from dotenv import load_dotenv

from app.schemas.optimize_schema import Clarification, PromptBuildResult, PromptSection
from app.services.prompt_templates import load_mode_prompt, load_system_prompt, load_task_adapter_prompt, load_user_runtime_prompt


BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"


class LLMClientError(Exception):
    """Error raised when a configured LLM provider cannot return valid output.

    Notes:
        The API layer converts this exception into HTTP 502. This avoids hiding
        real integration failures behind mock fallback behavior.
    """


class LLMOutputFormatError(LLMClientError):
    """Error raised when the model response content violates the output contract."""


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

    if mode in {"professional", "structured"} and task_type != "engineering_analysis" and len("".join(text.split())) <= 220:
        optimized_prompt = (
            "# 任务目标\n"
            f"请基于以下原始需求完成任务：{text}\n\n"
            "## 执行要求\n"
            "- 明确任务对象、关键动作和需要保留的约束。\n"
            "- 按可执行顺序组织要求，避免泛泛描述。\n\n"
            "## 输出要求\n"
            "- 输出可直接复制给 AI 使用的提示词。\n"
            "- 保持结构清晰，避免过度扩写。\n\n"
            "## 约束条件\n"
            "- 不编造用户未提供的事实、路径、文件或业务背景。\n"
            "- 保留原始需求中的专有术语、变量、路径和明确限制。"
        )
    elif mode in {"professional", "structured"} and task_type == "engineering_analysis":
        optimized_prompt = (
            "# 任务目标\n"
            f"请围绕以下原始需求完成工程分析：{text}\n\n"
            "## 分析范围\n"
            "- 识别目标项目、相关模块、模板、配置或输出链路。\n"
            "- 说明输出格式控制、提示词模板、后处理或约束机制如何协同工作。\n\n"
            "## 执行要求\n"
            "1. 先理解任务意图，再定位可能相关的代码与配置。\n"
            "2. 拆解关键实现环节，说明每一步如何影响最终输出。\n"
            "3. 评估该机制是否可被其他提示词优化项目借鉴，并说明限制与风险。\n\n"
            "## 输出格式\n"
            "请使用 Markdown 小标题和编号列表输出分析结论，避免泛泛而谈。"
        )
    elif mode in {"professional", "structured"}:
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


def generate_llm_result(
    raw_prompt: str,
    mode: str,
    task_type: str,
    task_adapter: str = "",
    output_shape: str = "",
    routing_reasons: list[str] | None = None,
) -> tuple[str, Clarification]:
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

    payload = _post_chat_completion(raw_prompt, mode, task_type, task_adapter, output_shape, routing_reasons or [])
    return normalize_optimization_payload(payload)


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
    task_adapter: str = "",
    output_shape: str = "",
    strategy_confidence: float | None = None,
    routing_reasons: list[str] | None = None,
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
    task_adapter_template = load_task_adapter_prompt(task_adapter)
    user_runtime_template = load_user_runtime_prompt()
    normalized_prompt = raw_prompt.strip()
    routing_reasons = routing_reasons or []
    runtime_context = {
        "mode": resolved_mode,
        "task_type": task_type,
        "task_adapter": task_adapter,
        "output_shape": output_shape,
        "routing_reasons": routing_reasons,
    }
    evidence_context = {
        "original_prompt": normalized_prompt,
    }
    context_json = "```json\n" f"{json.dumps(runtime_context, ensure_ascii=False, indent=2)}\n" "```"
    evidence_json = "```json\n" f"{json.dumps(evidence_context, ensure_ascii=False, indent=2)}\n" "```"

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
    ]
    if task_adapter_template is not None:
        sections.append(
            _make_prompt_section(
                name="Task Adapter Prompt",
                role="system",
                source=task_adapter_template.name,
                content=task_adapter_template.content,
            )
        )
    sections.extend(
        [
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
            _make_prompt_section(
                name="Original Prompt Evidence JSON",
                role="user",
                source="request.raw_prompt.evidence",
                content=evidence_json,
            ),
        ]
    )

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
        task_adapter=task_adapter,
        output_shape=output_shape,
        strategy_confidence=strategy_confidence,
        routing_reasons=routing_reasons,
        model=model,
        selected_templates={
            "global_system": system_template.name,
            "mode_system": mode_template.name,
            "task_adapter": task_adapter_template.name if task_adapter_template is not None else "",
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
        warnings.append("手动 mode 只锁定优化深度，task_type 仍按输入识别")
    if task_type == "simple_task":
        warnings.append("simple_task 不触发复杂任务模型路由")
    if _looks_like_document_without_body(raw_prompt):
        warnings.append("输入疑似报告/文档内容但未提供具体正文")
    if _looks_like_git_task(raw_prompt) and task_type not in {"engineering_task", "engineering_analysis", "engineering_implementation"}:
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


def _post_chat_completion(
    raw_prompt: str,
    mode: str,
    task_type: str,
    task_adapter: str = "",
    output_shape: str = "",
    routing_reasons: list[str] | None = None,
) -> dict:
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
        "messages": build_prompt_result(
            raw_prompt=raw_prompt,
            requested_mode=mode,
            resolved_mode=mode,
            task_type=task_type,
            model=model,
            task_adapter=task_adapter,
            output_shape=output_shape,
            routing_reasons=routing_reasons or [],
        ).messages,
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

    return parse_json_object_content(content)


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


def parse_json_object_content(content: str) -> dict:
    """Parse assistant message content as JSON.

    Args:
        content: Raw assistant message content. It may be plain JSON or wrapped
        in a markdown code fence, and may include short explanatory text around
        the JSON object.

    Returns:
        dict: Parsed model payload containing ``optimized_prompt`` and
        ``clarification``.

    Raises:
        LLMOutputFormatError: If the content cannot be decoded as a JSON object.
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
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        extracted = _extract_first_json_object(text)
        if extracted is None:
            raise LLMOutputFormatError("LLM message content is not valid JSON.") from exc
        try:
            payload = json.loads(extracted)
        except json.JSONDecodeError as nested_exc:
            raise LLMOutputFormatError("LLM message content is not valid JSON.") from nested_exc

    if not isinstance(payload, dict):
        raise LLMOutputFormatError("LLM message content is not a JSON object.")
    return payload


def _parse_json_content(content: str) -> dict:
    """Backward-compatible wrapper used by parser and judge modules."""
    return parse_json_object_content(content)


def normalize_optimization_payload(payload: dict) -> tuple[str, Clarification]:
    """Normalize and validate the optimizer response payload.

    The API contract stays strict while tolerating common model field aliases.
    This keeps format recovery centralized for fast and iteration paths instead
    of letting every caller handle model drift differently.
    """
    if not isinstance(payload, dict):
        raise LLMOutputFormatError("LLM response is not a JSON object.")

    optimized_prompt = _first_non_empty_string(
        payload,
        ("optimized_prompt", "prompt", "result", "optimizedPrompt", "content"),
    )
    if not optimized_prompt:
        raise LLMOutputFormatError("LLM response is missing optimized_prompt.")

    clarification_data = payload.get("clarification") or {}
    if not isinstance(clarification_data, dict):
        clarification_data = {}

    confirmed = _normalize_string_list(clarification_data.get("confirmed", []))
    missing = _normalize_string_list(clarification_data.get("missing", []))
    return optimized_prompt, Clarification(confirmed=confirmed, missing=missing)


def _first_non_empty_string(payload: dict, keys: tuple[str, ...]) -> str:
    for key in keys:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _normalize_string_list(value) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _extract_first_json_object(text: str) -> str | None:
    start = text.find("{")
    while start >= 0:
        candidate = _scan_json_object_from(text, start)
        if candidate is not None:
            return candidate
        start = text.find("{", start + 1)
    return None


def _scan_json_object_from(text: str, start: int) -> str | None:
    depth = 0
    in_string = False
    escaped = False

    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]

    return None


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



