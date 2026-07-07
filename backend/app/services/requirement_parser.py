import json
import re
from pathlib import Path

from app.schemas.optimize_schema import ParsedRequirement
from app.services.llm_client import (
    DEFAULT_OPENAI_BASE_URL,
    LLMClientError,
    _env_float,
    _env_int,
    _env_value,
    _parse_json_content,
    _select_model,
    _send_chat_completion_request,
)


BACKEND_DIR = Path(__file__).resolve().parents[2]
PARSER_TEMPLATE_PATH = BACKEND_DIR / "app" / "prompts" / "parser" / "requirement_parser.md"


def parse_requirement(raw_prompt: str, mode: str, task_type: str) -> ParsedRequirement:
    """Extract structured requirement fields with LLM first and deterministic fallback."""
    provider = _env_value("LLM_PROVIDER", "mock").lower()
    api_key = _env_value("LLM_API_KEY")
    model = _select_model(task_type)

    if provider in {"", "mock"} or not api_key or not model:
        return parse_requirement_fallback(raw_prompt, mode, task_type)

    try:
        payload = _post_requirement_parser(raw_prompt, mode, task_type, model)
        return _coerce_parsed_requirement(payload, raw_prompt, task_type)
    except (LLMClientError, ValueError, TypeError):
        return parse_requirement_fallback(raw_prompt, mode, task_type)


def parse_requirement_fallback(raw_prompt: str, mode: str, task_type: str) -> ParsedRequirement:
    """Best-effort local extraction for parser failures and mock mode."""
    text = raw_prompt.strip()
    file_paths = _extract_file_paths(text)
    original_sentences = _extract_original_sentences(text)
    source_terms = _extract_source_terms(text)
    legacy_constraints = _extract_constraints(text)
    required_actions = _extract_required_actions(text)
    outputs = _extract_outputs(text)
    key_facts = _build_key_facts(text, file_paths, source_terms, original_sentences, legacy_constraints)
    actions = _build_actions(text, required_actions, original_sentences)
    constraints = _build_constraints(text, legacy_constraints)
    variables = _extract_variables(text)

    intent = _infer_intent(text, required_actions)
    missing = _extract_missing(text)
    missing_info = [item["field"] for item in missing]

    return ParsedRequirement(
        intent=intent,
        task_type=task_type,
        key_facts=key_facts,
        actions=actions,
        constraints=constraints,
        required_actions=required_actions,
        outputs=outputs,
        variables=variables,
        missing=missing,
        summary=_build_summary(intent, key_facts, actions, constraints),
        missing_info=missing_info,
        file_paths=file_paths,
        source_terms=source_terms,
        original_sentences=original_sentences,
    )


def build_requirement_parser_messages(raw_prompt: str, mode: str, task_type: str) -> list[dict[str, str]]:
    """Build OpenAI-compatible messages for structured requirement extraction."""
    template = PARSER_TEMPLATE_PATH.read_text(encoding="utf-8").strip()
    runtime_context = {
        "mode": mode,
        "task_type": task_type,
    }
    user_content = (
        "请根据 Requirement Parser Template 抽取以下原始提示词。\n\n"
        "## Runtime Context JSON\n"
        "```json\n"
        f"{json.dumps(runtime_context, ensure_ascii=False, indent=2)}\n"
        "```\n\n"
        "## Original Prompt\n"
        f"{raw_prompt.strip()}"
    )
    return [
        {"role": "system", "content": template},
        {"role": "user", "content": user_content},
    ]


def format_generation_input_with_requirement(raw_prompt: str, parsed_requirement: ParsedRequirement | None) -> str:
    """Attach compact parser context to generation input without changing public API shape."""
    if parsed_requirement is None:
        return raw_prompt

    compact_context = build_parsed_requirement_context(parsed_requirement)
    if not compact_context:
        return raw_prompt

    return (
        f"{raw_prompt.strip()}\n\n"
        "## Parsed Requirement Compact Context\n"
        "以下为 Requirement Parser Agent 抽取的轻量上下文。生成优化后提示词时优先保留 preserve=exact "
        "和 importance=high 的内容；基础优化也不得删除路径、术语、章节位置、动作、原文句子和流程约束。\n"
        f"{compact_context}"
    )


def build_parsed_requirement_context(parsed_requirement: ParsedRequirement) -> str:
    """Build a compact, de-duplicated context for prompt generation."""
    lines = []
    seen_values = set()

    if parsed_requirement.intent:
        lines.append(f"- intent: {parsed_requirement.intent}")
    if parsed_requirement.task_type:
        lines.append(f"- task_type: {parsed_requirement.task_type}")
    if parsed_requirement.summary:
        lines.append(f"- summary: {parsed_requirement.summary}")

    key_fact_lines = []
    for fact in parsed_requirement.key_facts:
        if not _should_include_fact(fact):
            continue
        value = _field(fact, "value")
        if not value or _is_duplicate(value, seen_values):
            continue
        key_fact_lines.append(
            "- "
            f"{_field(fact, 'key') or _field(fact, 'role')}: {value} "
            f"(role={_field(fact, 'role') or 'other'}, preserve={_field(fact, 'preserve') or 'meaning'}, "
            f"importance={_field(fact, 'importance') or 'medium'})"
        )

    action_lines = []
    for action in parsed_requirement.actions:
        if _field(action, "preserve") != "exact":
            continue
        content = _field(action, "content")
        target = _field(action, "target")
        position = _field(action, "position")
        if content and _is_duplicate(content, seen_values):
            continue
        detail = "; ".join(item for item in (f"target={target}" if target else "", f"position={position}" if position else "", f"content={content}" if content else "") if item)
        if detail:
            action_lines.append(f"- {_field(action, 'type') or 'other'}: {detail}")

    constraint_lines = []
    for constraint in parsed_requirement.constraints:
        if _field(constraint, "importance") != "high":
            continue
        value = _field(constraint, "value")
        if not value or _is_duplicate(value, seen_values):
            continue
        constraint_lines.append(f"- {_field(constraint, 'type') or 'other'}: {value}")

    output_lines = []
    for output in parsed_requirement.outputs:
        if output and not _is_duplicate(output, seen_values):
            output_lines.append(f"- {output}")

    variable_lines = []
    for variable in parsed_requirement.variables:
        value = _field(variable, "value")
        if value and not _is_duplicate(value, seen_values):
            variable_lines.append(f"- {_field(variable, 'key') or 'variable'}: {value}")

    _extend_section(lines, "key_facts", key_fact_lines)
    _extend_section(lines, "actions", action_lines)
    _extend_section(lines, "constraints", constraint_lines)
    _extend_section(lines, "outputs", output_lines)
    _extend_section(lines, "variables", variable_lines)
    return "\n".join(lines).strip()


def _post_requirement_parser(raw_prompt: str, mode: str, task_type: str, model: str) -> dict:
    base_url = _env_value("LLM_BASE_URL", DEFAULT_OPENAI_BASE_URL).rstrip("/")
    endpoint = f"{base_url}/chat/completions"
    body = {
        "model": model,
        "messages": build_requirement_parser_messages(raw_prompt, mode, task_type),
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
        raise LLMClientError("Requirement parser response is missing message content.") from exc

    return _parse_json_content(content)


def _coerce_parsed_requirement(payload: dict, raw_prompt: str, task_type: str) -> ParsedRequirement:
    parsed = ParsedRequirement.model_validate(payload)
    fallback = parse_requirement_fallback(raw_prompt, "", task_type)

    # Keep deterministic high-value fields if the model omits exact spans.
    return parsed.model_copy(
        update={
            "key_facts": _merge_dicts(parsed.key_facts, fallback.key_facts, "value"),
            "actions": _merge_dicts(parsed.actions, fallback.actions, "content"),
            "constraints": _merge_dicts(parsed.constraints, fallback.constraints, "value"),
            "summary": parsed.summary or fallback.summary,
            "file_paths": _merge_unique(parsed.file_paths, fallback.file_paths),
            "source_terms": _merge_unique(parsed.source_terms, fallback.source_terms),
            "original_sentences": _merge_unique(parsed.original_sentences, fallback.original_sentences),
            "required_actions": _merge_unique(parsed.required_actions, fallback.required_actions),
            "missing_info": _merge_unique(parsed.missing_info, fallback.missing_info),
        }
    )


def _build_key_facts(
    text: str,
    file_paths: list[str],
    source_terms: list[str],
    original_sentences: list[str],
    constraints: list[str],
) -> list[dict[str, str]]:
    facts = []
    for path in file_paths:
        facts.append(_fact("target_path", path, "target", path, "exact", "high"))

    for term in source_terms:
        role = "location" if _looks_like_location(term) else "term"
        facts.append(_fact("location" if role == "location" else "term", term, role, term, "exact", "high"))

    for sentence in original_sentences:
        facts.append(_fact("exact_text", sentence, "exact_text", sentence, "exact", "high"))

    for constraint in constraints:
        if _looks_like_location(constraint):
            facts.append(_fact("location", constraint, "location", constraint, "exact", "high"))

    for label in ("目标用户", "功能点", "关键词", "指标", "字段"):
        for value in _extract_labeled_values(text, label):
            for item in _split_list_values(value):
                facts.append(_fact(label, item, "term", item, "meaning", "high"))

    for metric in _extract_metric_terms(text):
        facts.append(_fact("metric", metric, "term", metric, "exact", "high"))

    return _unique_dicts(facts, "value")


def _build_actions(text: str, required_actions: list[str], original_sentences: list[str]) -> list[dict[str, str]]:
    actions = []
    target = _first_match(text, r"(?:修改|新增|插入|删除|分析|生成|对比|检查|验证|保留|翻译|总结)\s*([^，。；;\n]*?)(?:中|里|的|，|。|；|;|$)")
    position = _first_match(text, r"位置[:：]([^。；;\n]+)") or _first_location(text)
    insert_content = original_sentences[0] if original_sentences else _first_match(
        text, r"(?:新增|插入|保留|引用)(?:一句|文本|内容)?[:：]([^。；;\n]+)"
    )

    if insert_content:
        actions.append(
            {
                "type": "insert_text",
                "target": target or "",
                "position": position or "",
                "content": insert_content,
                "preserve": "exact",
            }
        )

    for action in required_actions:
        actions.append(
            {
                "type": _infer_action_type(action),
                "target": _infer_action_target(action),
                "position": position or "",
                "content": action,
                "preserve": "meaning",
            }
        )

    return _unique_dicts(actions, "content")


def _build_constraints(text: str, constraints: list[str]) -> list[dict[str, str]]:
    result = []
    for constraint in constraints:
        result.append(
            {
                "type": "workflow" if "验证" in constraint else "scope",
                "value": constraint,
                "importance": "high",
            }
        )

    for pattern in (r"((?:必须|不要|禁止|仅|只|保留|保持|先|再|完成后|完成.*?后|统一|不得|验证|检查)[^。；;\n]*)",):
        for item in re.findall(pattern, text):
            result.append(
                {
                    "type": _infer_constraint_type(item),
                    "value": item.strip(),
                    "importance": "high",
                }
            )

    return _unique_dicts(result, "value")


def _extract_variables(text: str) -> list[dict[str, str]]:
    variables = []
    for marker in ("主题", "风格", "角色", "输出格式", "格式", "语气", "语言"):
        match = re.search(rf"{marker}[:：]([^。；;\n]+)", text)
        if match:
            variables.append({"key": marker, "value": match.group(1).strip(), "source_text": match.group(0)})
    return _unique_dicts(variables, "key")


def _extract_file_paths(text: str) -> list[str]:
    windows_paths = [_clean_path(match) for match in re.findall(r"[A-Za-z]:\\[^。；;，,\n\r]+", text)]
    relative_paths = re.findall(
        r"(?<![\w:])(?:\.{1,2}[\\/])?(?:[\w.-]+[\\/])+[\w.-]+\.(?:py|js|ts|tsx|jsx|json|md|txt|csv|xlsx|docx|pdf|yaml|yml|toml)",
        text,
    )
    filenames = re.findall(r"(?<![\w.-])[\w.-]+\.(?:py|js|ts|tsx|jsx|json|md|txt|csv|xlsx|docx|pdf|yaml|yml|toml)", text)
    urls = re.findall(r"https?://[^\s。；;，,\n\r]+", text)
    return _unique([*windows_paths, *relative_paths, *filenames, *urls])


def _extract_original_sentences(text: str) -> list[str]:
    quoted = re.findall(r"['\"]([^'\"]{12,})['\"]", text)
    english_sentences = re.findall(r"([A-Z][A-Za-z0-9,;:\-+()\s]+?\.)", text)
    return _unique([item.strip() for item in quoted + english_sentences if len(item.strip()) >= 12])


def _extract_source_terms(text: str) -> list[str]:
    terms = []
    plus_terms = re.findall(r"([A-Za-z][A-Za-z0-9\- ]+(?:\s*\+\s*[A-Za-z][A-Za-z0-9\- ]+)+)", text)
    terms.extend(item.strip() for item in plus_terms)

    quoted = re.findall(r"[`'\"]([^`'\"]{2,80})[`'\"]", text)
    terms.extend(item.strip() for item in quoted)

    code_identifiers = re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", text)
    terms.extend(item for item in code_identifiers if "_" in item or item.isupper())

    locations = _extract_locations(text)
    terms.extend(locations)

    colon_values = []
    for label in ("明确", "目标用户", "功能点", "关键词", "指标", "字段", "错误"):
        for value in _extract_labeled_values(text, label):
            colon_values.extend(_split_list_values(value))
    terms.extend(colon_values)
    terms.extend(item.strip() for item in re.findall(r"错误\s+([^。；;，,\n]+)", text) if item.strip())

    return _unique(terms)


def _extract_constraints(text: str) -> list[str]:
    constraints = []
    for location in _extract_locations(text):
        constraints.append(location)

    constraints.extend(match.strip() for match in re.findall(r"(在完成[^。；;\n]*?后[^。；;\n]*)", text))
    for match in re.findall(r"((?:明确|必须|不要|禁止|仅|只|保留|保持|先|再|完成后|完成.*?后|统一|不得|验证|检查)[^。；;\n]*)", text):
        constraints.extend(_split_constraint_values(match.strip()))

    return _unique(constraints)


def _extract_required_actions(text: str) -> list[str]:
    actions = []
    verbs = "修改|优化|改写|新增|插入|删除|分析|生成|对比|检查|验证|保留|翻译|总结|整理|修复|运行"
    clauses = [clause.strip() for clause in re.split(r"[。；;\n]", text) if clause.strip()]
    for clause in clauses:
        for verb_match in re.finditer(verbs, clause):
            actions.append(clause[verb_match.start() :].strip(" ，,"))

    if not actions and text:
        actions.append(text[:80])
    return _unique(actions)


def _extract_outputs(text: str) -> list[str]:
    outputs = []
    for marker in ("输出", "生成", "交付", "返回"):
        match = re.search(rf"{marker}[:：]?([^。；;\n]+)", text)
        if match:
            value = match.group(1).strip()
            if value:
                outputs.append(value)
    return _unique(outputs)


def _infer_intent(text: str, required_actions: list[str]) -> str:
    if required_actions:
        return required_actions[0]
    return text[:80]


def _build_summary(
    intent: str,
    key_facts: list[dict[str, str]],
    actions: list[dict[str, str]],
    constraints: list[dict[str, str]],
) -> str:
    parts = [intent] if intent else []
    first_action = next((_field(action, "content") or _field(action, "type") for action in actions), "")
    if first_action:
        parts.append(first_action)
    first_constraint = next((_field(constraint, "value") for constraint in constraints), "")
    if first_constraint:
        parts.append(first_constraint)
    if not parts and key_facts:
        parts.append(_field(key_facts[0], "value"))
    return "；".join(item for item in parts if item)[:180]


def _fact(
    key: str,
    value: str,
    role: str,
    source_text: str,
    preserve: str,
    importance: str,
) -> dict[str, str]:
    return {
        "key": key,
        "value": value,
        "role": role,
        "source_text": source_text,
        "preserve": preserve,
        "importance": importance,
    }


def _first_match(text: str, pattern: str) -> str:
    match = re.search(pattern, text, re.I)
    return match.group(1).strip() if match else ""


def _infer_action_type(action: str) -> str:
    if any(word in action for word in ("新增", "插入")):
        return "insert_text"
    if any(word in action for word in ("修改", "改写", "优化")):
        return "modify_text"
    if "分析" in action:
        return "analyze"
    if "对比" in action:
        return "compare"
    if "检查" in action:
        return "check"
    if any(word in action for word in ("生成", "整理", "总结")):
        return "generate"
    if "验证" in action:
        return "verify"
    return "other"


def _infer_action_target(action: str) -> str:
    match = re.search(r"(?:修改|优化|改写|新增|插入|删除|分析|生成|对比|检查|验证|保留|翻译|总结|整理|修复)\s*([^，。；;\n]*?)(?:中|里|的|，|。|；|;|$)", action)
    return match.group(1).strip() if match else ""


def _infer_constraint_type(value: str) -> str:
    if any(word in value for word in ("不要", "禁止", "不得")):
        return "prohibition"
    if any(word in value for word in ("格式", "Markdown", "JSON", "表格")):
        return "format"
    if any(word in value for word in ("兼容", "保持", "保留")):
        return "compatibility" if "兼容" in value else "quality"
    if any(word in value for word in ("先", "再", "完成", "统一", "验证", "检查", "运行")):
        return "workflow"
    if any(word in value for word in ("仅", "只")):
        return "scope"
    return "other"


def _extract_missing(text: str) -> list[dict[str, str]]:
    reference_patterns = (
        "根据上述",
        "结合上述",
        "按上述",
        "根据上面",
        "结合上面",
        "按上面",
        "根据这些",
        "结合这些",
        "按这些",
        "结合提供的",
        "根据提供的",
    )
    if not any(pattern in text for pattern in reference_patterns):
        return []
    if any(marker in text for marker in ("正文：", "原文：", "内容如下", "```", "如下：")):
        return []
    return [
        {
            "field": "引用的上下文内容",
            "level": "optional",
            "question": "如需更精确处理，请补充被引用的上下文内容。",
        }
    ]


def _extract_labeled_values(text: str, label: str) -> list[str]:
    return [item.strip() for item in re.findall(rf"{label}[:：]([^。；;\n]+)", text) if item.strip()]


def _clean_path(value: str) -> str:
    cleaned = value.strip()
    for marker in (
        " 整理",
        " 修改",
        " 分析",
        " 生成",
        " 对比",
        " 检查",
        " 验证",
        " 总结",
        " 翻译",
    ):
        if marker in cleaned:
            cleaned = cleaned.split(marker, 1)[0]
    return cleaned.rstrip(" ，,。；;")


def _split_list_values(value: str) -> list[str]:
    parts = re.split(r"[、,，/]|(?:\s+和\s+)|(?:\s+与\s+)", value)
    return [part.strip() for part in parts if part.strip()]


def _split_constraint_values(value: str) -> list[str]:
    parts = re.split(r"[，,]", value)
    result = []
    for part in parts:
        stripped = part.strip()
        if not stripped:
            continue
        if re.search(r"(明确|必须|不要|禁止|仅|只|保留|保持|先|再|完成后|完成.*?后|统一|不得|验证|检查)", stripped):
            result.append(stripped)
    return result or [value]


def _extract_metric_terms(text: str) -> list[str]:
    terms = []
    metric_markers = ("率", "额", "量", "数", "GMV", "PV", "UV", "CTR", "ROI")
    terms.extend(
        item.strip()
        for item in re.findall(r"(?:月度|年度|季度|每日|每周|每月)\s*[A-Za-z][A-Za-z0-9_]*", text)
    )
    candidates = re.findall(r"[A-Za-z]+|[\u4e00-\u9fffA-Za-z0-9_]+", text)
    for candidate in candidates:
        if any(marker in candidate for marker in metric_markers):
            terms.append(candidate)
    return _unique(terms)


def _extract_locations(text: str) -> list[str]:
    patterns = (
        r"Section\s*\d+[^\s。；;，,\n\r]*",
        r"第[一二三四五六七八九十\d]+[章节段][^。；;，,\n\r]*",
        r"位置[:：][^。；;\n]+",
        r"(?:文件|文档|页面|函数|模块|段落|标题)[^。；;，,\n\r]*(?:开头|末尾|之前|之后|下方|上方|内部|中)",
    )
    locations = []
    for pattern in patterns:
        locations.extend(match.strip() for match in re.findall(pattern, text, re.I))
    return _unique(locations)


def _first_location(text: str) -> str:
    locations = _extract_locations(text)
    return locations[0] if locations else ""


def _looks_like_location(value: str) -> bool:
    return bool(re.search(r"(Section\s*\d+|第[一二三四五六七八九十\d]+[章节段]|位置[:：]|开头|末尾|之前|之后|下方|上方|内部)", value, re.I))


def _should_include_fact(fact: dict[str, str]) -> bool:
    return _field(fact, "importance") == "high" or _field(fact, "preserve") == "exact"


def _extend_section(lines: list[str], title: str, section_lines: list[str]) -> None:
    if not section_lines:
        return
    lines.append(f"- {title}:")
    lines.extend(section_lines)


def _field(item: dict[str, str], key: str) -> str:
    value = item.get(key, "")
    return str(value).strip() if value is not None else ""


def _is_duplicate(value: str, seen_values: set[str]) -> bool:
    normalized = " ".join(str(value).strip().split())
    if not normalized or normalized in seen_values:
        return True
    seen_values.add(normalized)
    return False


def _merge_dicts(left: list[dict[str, str]], right: list[dict[str, str]], key: str) -> list[dict[str, str]]:
    return _unique_dicts([*left, *right], key)


def _unique_dicts(items: list[dict[str, str]], key: str) -> list[dict[str, str]]:
    result = []
    seen = set()
    for item in items:
        normalized = " ".join(str(item.get(key, "")).strip().split())
        if not normalized:
            normalized = " ".join(str(item).strip().split())
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(item)
    return result


def _merge_unique(left: list[str], right: list[str]) -> list[str]:
    return _unique([*left, *right])


def _unique(items: list[str]) -> list[str]:
    result = []
    seen = set()
    for item in items:
        normalized = " ".join(str(item).strip().split())
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return result
