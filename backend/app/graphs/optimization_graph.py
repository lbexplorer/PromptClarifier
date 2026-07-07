from functools import lru_cache
from time import perf_counter
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from app.schemas.optimize_schema import Clarification, OptimizeRequest, OptimizeResponse, ParsedRequirement, SelfCheckResult
from app.services.llm_client import generate_llm_result, select_model_label
from app.services.mode_detector import ManualModeDetector
from app.services.requirement_parser import format_generation_input_with_requirement, parse_requirement
from app.services.requirement_self_check import run_requirement_self_check


class OptimizationState(TypedDict, total=False):
    """Minimal graph state for the Phase 1 optimization skeleton."""

    raw_prompt: str
    requested_mode: str
    resolved_mode: str
    task_type: str
    model: str
    parsed_requirement: ParsedRequirement
    self_check: SelfCheckResult
    optimized_prompt: str
    clarification: Clarification
    full_text: str
    response: OptimizeResponse
    warnings: list[str]
    trace: list[dict[str, Any]]


def run_optimization_graph(request: OptimizeRequest) -> OptimizeResponse:
    """Run the Phase 1 LangGraph skeleton and return the existing API response."""
    graph = _build_optimization_graph()
    final_state = graph.invoke(
        {
            "raw_prompt": request.raw_prompt,
            "requested_mode": request.mode,
            "warnings": [],
            "trace": [],
        }
    )
    return final_state["response"]


def detect_mode_node(state: OptimizationState) -> OptimizationState:
    started_at = perf_counter()
    resolved_mode = ManualModeDetector().detect(state["raw_prompt"], state.get("requested_mode", "auto"))

    return {
        "resolved_mode": resolved_mode.mode,
        "task_type": resolved_mode.task_type,
        "model": select_model_label(resolved_mode.task_type),
        "trace": _append_trace(
            state,
            node="detect_mode_node",
            started_at=started_at,
            summary=f"{state.get('requested_mode', 'auto')} -> {resolved_mode.mode}/{resolved_mode.task_type}",
        ),
    }


def generate_prompt_node(state: OptimizationState) -> OptimizationState:
    started_at = perf_counter()
    generation_input = format_generation_input_with_requirement(state["raw_prompt"], state.get("parsed_requirement"))
    optimized_prompt, clarification = generate_llm_result(
        generation_input,
        state["resolved_mode"],
        state["task_type"],
    )

    return {
        "optimized_prompt": optimized_prompt,
        "clarification": clarification,
        "trace": _append_trace(
            state,
            node="generate_prompt_node",
            started_at=started_at,
            summary=f"generated {len(optimized_prompt)} chars",
        ),
    }


def parse_requirement_node(state: OptimizationState) -> OptimizationState:
    started_at = perf_counter()
    parsed_requirement = parse_requirement(
        state["raw_prompt"],
        state["resolved_mode"],
        state["task_type"],
    )

    return {
        "parsed_requirement": parsed_requirement,
        "trace": _append_trace(
            state,
            node="parse_requirement_node",
            started_at=started_at,
            summary=f"parsed intent: {parsed_requirement.intent[:80]}",
        ),
    }


def self_check_node(state: OptimizationState) -> OptimizationState:
    started_at = perf_counter()
    self_check = run_requirement_self_check(
        state.get("optimized_prompt", ""),
        state.get("parsed_requirement"),
    )
    warnings = [*state.get("warnings", []), *self_check.warnings]

    return {
        "self_check": self_check,
        "warnings": warnings,
        "trace": _append_trace(
            state,
            node="self_check_node",
            started_at=started_at,
            summary=f"missing {len(self_check.missing_items)} of {len(self_check.checked_items)} checked items",
        ),
    }


def finalize_node(state: OptimizationState) -> OptimizationState:
    started_at = perf_counter()
    clarification = state["clarification"]
    confirmed = "、".join(clarification.confirmed)
    missing = "、".join(clarification.missing)
    full_text = (
        "【优化后提示词】\n"
        f"{state['optimized_prompt']}\n\n"
        "【需求澄清】\n"
        f"已明确：{confirmed}。\n"
        f"仍需补充：{missing}。"
    )

    response = OptimizeResponse(
        mode=state["resolved_mode"],
        model=state["model"],
        task_type=state["task_type"],
        optimized_prompt=state["optimized_prompt"],
        clarification=clarification,
        full_text=full_text,
    )

    return {
        "full_text": full_text,
        "response": response,
        "trace": _append_trace(
            state,
            node="finalize_node",
            started_at=started_at,
            summary="assembled OptimizeResponse",
        ),
    }


@lru_cache(maxsize=1)
def _build_optimization_graph():
    workflow = StateGraph(OptimizationState)
    workflow.add_node("detect_mode", detect_mode_node)
    workflow.add_node("parse_requirement", parse_requirement_node)
    workflow.add_node("generate_prompt", generate_prompt_node)
    workflow.add_node("self_check", self_check_node)
    workflow.add_node("finalize", finalize_node)

    workflow.set_entry_point("detect_mode")
    workflow.add_edge("detect_mode", "parse_requirement")
    workflow.add_edge("parse_requirement", "generate_prompt")
    workflow.add_edge("generate_prompt", "self_check")
    workflow.add_edge("self_check", "finalize")
    workflow.add_edge("finalize", END)

    return workflow.compile()


def _append_trace(
    state: OptimizationState,
    *,
    node: str,
    started_at: float,
    summary: str,
) -> list[dict[str, Any]]:
    trace = list(state.get("trace", []))
    trace.append(
        {
            "node": node,
            "summary": summary,
            "latency_ms": round((perf_counter() - started_at) * 1000, 2),
        }
    )
    return trace
