import json
import os
from pathlib import Path
from urllib import error, request

from dotenv import load_dotenv

from app.schemas.optimize_schema import Clarification


BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"


class LLMClientError(Exception):
    """真实模型调用失败时抛出，避免开发阶段误把 Mock 回退当作接入成功。"""


def _load_env() -> None:
    load_dotenv(PROJECT_ROOT / ".env")
    load_dotenv(BACKEND_DIR / ".env")


def _env_value(name: str, default: str = "") -> str:
    _load_env()
    return os.getenv(name, default).strip()


def _env_float(name: str, default: float) -> float:
    raw_value = _env_value(name, str(default))
    try:
        return float(raw_value)
    except ValueError as exc:
        raise LLMClientError(f"{name} must be a number.") from exc


def _env_int(name: str) -> int | None:
    raw_value = _env_value(name)
    if not raw_value:
        return None

    try:
        return int(raw_value)
    except ValueError as exc:
        raise LLMClientError(f"{name} must be an integer.") from exc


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


def generate_llm_result(raw_prompt: str, mode: str, task_type: str) -> tuple[str, Clarification]:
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


def _post_chat_completion(raw_prompt: str, mode: str, task_type: str) -> dict:
    base_url = _env_value("LLM_BASE_URL", DEFAULT_OPENAI_BASE_URL).rstrip("/")
    model = _select_model(task_type)
    endpoint = f"{base_url}/chat/completions"
    body = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": _build_system_prompt(),
            },
            {
                "role": "user",
                "content": _build_user_prompt(raw_prompt, mode, task_type),
            },
        ],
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


def _build_system_prompt() -> str:
    return (
        "你是一个提示词澄清与优化助手。你的任务是将用户的原始需求优化为更清晰、"
        "可执行的提示词，并指出已经明确的信息和仍需补充的信息。"
        "必须只返回 JSON，不要返回 Markdown。"
    )


def _build_user_prompt(raw_prompt: str, mode: str, task_type: str) -> str:
    return (
        "请基于以下信息生成优化结果。\n"
        f"原始需求：{raw_prompt.strip()}\n"
        f"优化模式：{mode}\n"
        f"任务类型：{task_type}\n\n"
        "返回 JSON 格式：\n"
        "{\n"
        '  "optimized_prompt": "优化后的提示词",\n'
        '  "clarification": {\n'
        '    "confirmed": ["已经明确的信息"],\n'
        '    "missing": ["仍需用户补充的信息"]\n'
        "  }\n"
        "}"
    )
