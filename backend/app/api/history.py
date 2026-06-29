from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services.history_store import load_history_records, save_history_records


router = APIRouter(prefix="/api", tags=["history"])


class HistoryRecordsPayload(BaseModel):
    """History payload persisted by the local web application."""

    records: list[dict[str, Any]] = Field(default_factory=list)


@router.get("/history", response_model=HistoryRecordsPayload)
def get_history():
    """Return locally persisted prompt history records."""
    return HistoryRecordsPayload(records=load_history_records())


@router.put("/history", response_model=HistoryRecordsPayload)
def put_history(payload: HistoryRecordsPayload):
    """Persist prompt history records outside browser storage."""
    return HistoryRecordsPayload(records=save_history_records(payload.records))
