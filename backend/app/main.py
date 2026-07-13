from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.history import router as history_router
from app.api.optimize import router as optimize_router
from app.observability.langsmith import configure_langsmith_environment
from app.managed_state import get_managed_state


configure_langsmith_environment()
app = FastAPI(title="PromptClarifier API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(optimize_router)
app.include_router(history_router)


@app.get("/health")
def health_check():
    """Return a lightweight API health status.

    Returns:
        dict: A stable status payload used by local development checks.

    Notes:
        This endpoint intentionally avoids model or dependency checks so it can
        verify that the FastAPI process itself is reachable.
    """
    return {
        "status": "ok",
        "service": "promptclarifier",
        **get_managed_state(),
    }
