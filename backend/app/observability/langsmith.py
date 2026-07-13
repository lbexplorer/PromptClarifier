import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from app.schemas.optimize_schema import IterationRequest, IterationResponse, OptimizeRequest, OptimizeResponse


BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent
DEFAULT_LANGSMITH_PROJECT = "prompt-clarifier"
DEFAULT_LANGSMITH_ENDPOINT = "https://api.smith.langchain.com"


def load_project_env() -> None:
    """Load project and backend env files before tracing or model setup."""
    load_dotenv(PROJECT_ROOT / ".env")
    load_dotenv(BACKEND_DIR / ".env")


def configure_langsmith_environment() -> None:
    """Prepare LangSmith env vars without exposing secrets in application data."""
    load_project_env()
    api_key = os.getenv("LANGSMITH_API_KEY", "").strip()
    if not api_key:
        return

    # LangSmith tracing is opt-in via env, but local users often add only the
    # API key. Enable tracing for that explicit configuration unless disabled.
    if "LANGSMITH_TRACING" not in os.environ and "LANGCHAIN_TRACING_V2" not in os.environ:
        os.environ["LANGSMITH_TRACING"] = "true"
    if "LANGSMITH_PROJECT" not in os.environ:
        os.environ["LANGSMITH_PROJECT"] = DEFAULT_LANGSMITH_PROJECT
    if "LANGSMITH_ENDPOINT" not in os.environ:
        os.environ["LANGSMITH_ENDPOINT"] = DEFAULT_LANGSMITH_ENDPOINT


def is_langsmith_enabled() -> bool:
    configure_langsmith_environment()
    tracing = os.getenv("LANGSMITH_TRACING", os.getenv("LANGCHAIN_TRACING_V2", "")).strip().lower()
    return bool(os.getenv("LANGSMITH_API_KEY", "").strip()) and tracing in {"1", "true", "yes", "on"}


def build_langsmith_run_config(request: OptimizeRequest, operation: str) -> dict | None:
    """Build LangGraph runnable config used by LangSmith tracing.

    The metadata intentionally includes sizes and routing context only. Raw
    prompt content and API keys are excluded to avoid leaking sensitive data.
    """
    if not is_langsmith_enabled():
        return None

    normalized_operation = (operation or "optimize").strip() or "optimize"
    return {
        "run_name": f"PromptClarifier {normalized_operation}",
        "tags": [
            "prompt-clarifier",
            normalized_operation,
            f"mode:{request.mode}",
        ],
        "metadata": {
            "service": "prompt-clarifier",
            "operation": normalized_operation,
            "requested_mode": request.mode,
            "raw_prompt_chars": len(request.raw_prompt or ""),
        },
    }


def build_langsmith_extra(request: OptimizeRequest, operation: str) -> dict | None:
    config = build_langsmith_run_config(request, operation)
    if config is None:
        return None

    return {
        "project_name": os.getenv("LANGSMITH_PROJECT", DEFAULT_LANGSMITH_PROJECT),
        "tags": config["tags"],
        "metadata": config["metadata"],
    }


def summarize_optimize_input(inputs: dict) -> dict:
    """Return privacy-conscious LangSmith input fields for optimize runs."""
    request = inputs.get("request")
    if not isinstance(request, OptimizeRequest):
        return {"operation": "optimize"}

    summary = {
        "operation": "optimize",
        "requested_mode": request.mode,
        "raw_prompt_chars": len(request.raw_prompt or ""),
    }
    if _capture_prompt_preview():
        summary["raw_prompt_preview"] = _preview(request.raw_prompt)
    return summary


def summarize_optimize_output(output: Any) -> dict:
    """Summarize optimization output without logging full prompt bodies."""
    state = output if isinstance(output, dict) else {}
    response = state.get("response") if isinstance(state, dict) else output
    if not isinstance(response, OptimizeResponse):
        return {"operation": "optimize", "output_type": type(output).__name__}

    self_check = state.get("self_check") if isinstance(state, dict) else None
    trace = state.get("trace", []) if isinstance(state, dict) else []
    summary = {
        "operation": "optimize",
        "mode": response.mode,
        "model": response.model,
        "task_type": response.task_type,
        "optimized_prompt_chars": len(response.optimized_prompt or ""),
        "clarification_confirmed_count": len(response.clarification.confirmed),
        "clarification_missing_count": len(response.clarification.missing),
        "trace_nodes": _trace_latency_map(trace),
    }
    if self_check is not None:
        summary.update(
            {
                "self_check_checked_count": len(getattr(self_check, "checked_items", []) or []),
                "self_check_missing_count": len(getattr(self_check, "missing_items", []) or []),
                "self_check_warning_count": len(getattr(self_check, "warnings", []) or []),
            }
        )
    return summary


def summarize_graph_state_input(inputs: dict) -> dict:
    """Summarize LangGraph node state inputs for child trace rows."""
    state = inputs.get("state")
    if not isinstance(state, dict):
        return {"input_type": type(state).__name__}

    return {
        "requested_mode": state.get("requested_mode"),
        "resolved_mode": state.get("resolved_mode"),
        "task_type": state.get("task_type"),
        "task_adapter": state.get("task_adapter"),
        "output_shape": state.get("output_shape"),
        "raw_prompt_chars": len(state.get("raw_prompt") or ""),
    }


def summarize_graph_state_output(output: Any) -> dict:
    """Summarize LangGraph node outputs without full prompt content."""
    if not isinstance(output, dict):
        return {"output_type": type(output).__name__}

    summary = {
        "resolved_mode": output.get("resolved_mode"),
        "task_type": output.get("task_type"),
        "task_adapter": output.get("task_adapter"),
        "output_shape": output.get("output_shape"),
        "model": output.get("model"),
    }
    if "optimized_prompt" in output:
        summary["optimized_prompt_chars"] = len(output.get("optimized_prompt") or "")
    if "parsed_requirement" in output and output.get("parsed_requirement") is not None:
        parsed = output["parsed_requirement"]
        summary.update(
            {
                "key_facts_count": len(getattr(parsed, "key_facts", []) or []),
                "actions_count": len(getattr(parsed, "actions", []) or []),
                "constraints_count": len(getattr(parsed, "constraints", []) or []),
                "missing_count": len(getattr(parsed, "missing", []) or []),
            }
        )
    if "self_check" in output and output.get("self_check") is not None:
        self_check = output["self_check"]
        summary.update(
            {
                "self_check_checked_count": len(getattr(self_check, "checked_items", []) or []),
                "self_check_missing_count": len(getattr(self_check, "missing_items", []) or []),
                "self_check_warning_count": len(getattr(self_check, "warnings", []) or []),
            }
        )
    return {key: value for key, value in summary.items() if value not in (None, "", [])}


def summarize_iteration_input(inputs: dict) -> dict:
    """Return concise LangSmith input fields for iterative optimization."""
    request = inputs.get("request")
    if not isinstance(request, IterationRequest):
        return {"operation": "iterate"}

    return {
        "operation": "iterate",
        "mode": request.mode,
        "task_type": request.task_type,
        "version": request.version,
        "candidate_count": request.candidate_count,
        "raw_prompt_chars": len(request.raw_prompt or ""),
        "previous_prompt_chars": len(request.previous_optimized_prompt or ""),
        "user_feedback_chars": len(request.user_feedback or ""),
        "has_guidance_answer": request.guidance_answer is not None,
        "has_evaluation_context": request.evaluation is not None,
        "has_previous_quality_gate": request.previous_quality_gate is not None,
    }


def summarize_iteration_response(output: Any) -> dict:
    """Summarize iterative optimization result for LangSmith."""
    if not isinstance(output, IterationResponse):
        return {"operation": "iterate", "output_type": type(output).__name__}

    gate = output.quality_gate
    return {
        "operation": "iterate",
        "status": output.status,
        "mode": output.mode,
        "task_type": output.task_type,
        "version": output.version,
        "previous_version": output.previous_version,
        "active_version": output.active_version,
        "optimized_prompt_chars": len(output.optimized_prompt or ""),
        "candidate_count": len(output.candidates or []),
        "candidate_status_counts": _candidate_status_counts(output.candidates or []),
        "selected_candidate_id": output.selected_candidate_id,
        "quality_gate_status": gate.status if gate else None,
        "score_delta": gate.score_delta if gate else None,
        "blocking_issue_count": len(gate.blocking_issues) if gate else 0,
        "warning_count": len(gate.warnings) if gate else 0,
    }


def _trace_latency_map(trace: list[dict]) -> dict[str, float]:
    result = {}
    for item in trace or []:
        node = item.get("node")
        if node:
            result[str(node)] = float(item.get("latency_ms", 0))
    return result


def _candidate_status_counts(candidates: list) -> dict[str, int]:
    counts: dict[str, int] = {}
    for candidate in candidates:
        status = getattr(candidate, "status", "") or "generated"
        counts[status] = counts.get(status, 0) + 1
    return counts


def _capture_prompt_preview() -> bool:
    return os.getenv("LANGSMITH_CAPTURE_PROMPT_PREVIEW", "").strip().lower() in {"1", "true", "yes", "on"}


def _preview(text: str, limit: int = 120) -> str:
    compact = " ".join((text or "").split())
    if len(compact) <= limit:
        return compact
    return f"{compact[:limit]}..."
