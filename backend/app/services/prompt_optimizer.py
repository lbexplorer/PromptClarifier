from app.schemas.optimize_schema import OptimizeRequest, OptimizeResponse


def optimize_prompt(request: OptimizeRequest) -> OptimizeResponse:
    """Build the complete optimization response for the API route.

    Args:
        request: Raw prompt and optimization mode submitted by the frontend.

    Returns:
        OptimizeResponse: Model or mock output plus clarification data and a
        copy-ready ``full_text`` field.

    Notes:
        The API keeps this service entry point stable while Phase 1 delegates
        orchestration to the LangGraph skeleton.
    """
    from app.graphs.optimization_graph import run_optimization_graph

    return run_optimization_graph(request)
