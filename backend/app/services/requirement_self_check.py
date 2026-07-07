import re

from app.schemas.optimize_schema import ParsedRequirement, SelfCheckItem, SelfCheckResult


def run_requirement_self_check(optimized_prompt: str, parsed_requirement: ParsedRequirement | None) -> SelfCheckResult:
    """Check whether high-value parsed requirement items are preserved locally."""
    if parsed_requirement is None:
        return SelfCheckResult()

    checked_items = _collect_required_items(parsed_requirement)
    missing_items = [
        item for item in checked_items if not _contains_value(optimized_prompt, item.value)
    ]
    warnings = [
        f"SelfCheck: missing {item.source} value: {item.value}"
        for item in missing_items
    ]
    return SelfCheckResult(
        passed=not missing_items,
        checked_items=checked_items,
        missing_items=missing_items,
        warnings=warnings,
    )


def _collect_required_items(parsed_requirement: ParsedRequirement) -> list[SelfCheckItem]:
    items: list[SelfCheckItem] = []

    for fact in parsed_requirement.key_facts:
        value = _field(fact, "value")
        if not value:
            continue
        if _field(fact, "preserve") == "exact" or _field(fact, "importance") == "high":
            items.append(
                SelfCheckItem(
                    source=f"key_facts.{_field(fact, 'key') or _field(fact, 'role') or 'value'}",
                    value=value,
                    reason="high importance or exact preservation",
                    severity="warning",
                )
            )

    for action in parsed_requirement.actions:
        value = _field(action, "content")
        if value and _field(action, "preserve") == "exact":
            items.append(
                SelfCheckItem(
                    source=f"actions.{_field(action, 'type') or 'content'}",
                    value=value,
                    reason="exact action content",
                    severity="warning",
                )
            )

    for constraint in parsed_requirement.constraints:
        value = _field(constraint, "value")
        if value and _field(constraint, "importance") == "high":
            items.append(
                SelfCheckItem(
                    source=f"constraints.{_field(constraint, 'type') or 'value'}",
                    value=value,
                    reason="high importance constraint",
                    severity="warning",
                )
            )

    for output in parsed_requirement.outputs:
        value = str(output).strip()
        if value:
            items.append(
                SelfCheckItem(
                    source="outputs",
                    value=value,
                    reason="declared output",
                    severity="warning",
                )
            )

    return _deduplicate_items(items)


def _contains_value(text: str, value: str) -> bool:
    normalized_text = _normalize(text)
    normalized_value = _normalize(value)
    if not normalized_value:
        return True
    return normalized_value in normalized_text


def _normalize(value: str) -> str:
    return re.sub(r"\s+", " ", str(value).strip()).lower()


def _field(item: dict[str, str], key: str) -> str:
    value = item.get(key, "")
    return str(value).strip() if value is not None else ""


def _deduplicate_items(items: list[SelfCheckItem]) -> list[SelfCheckItem]:
    result = []
    seen = set()
    for item in items:
        marker = _normalize(item.value)
        if not marker or marker in seen:
            continue
        seen.add(marker)
        result.append(item)
    return result
