import json
from pathlib import Path
from typing import Any


BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_HISTORY_FILE = BACKEND_DIR / "data" / "history.json"


def load_history_records(path: Path | None = None) -> list[dict[str, Any]]:
    """Load persisted frontend history records from a local JSON file."""
    history_file = path or DEFAULT_HISTORY_FILE
    if not history_file.exists():
        return []

    try:
        payload = json.loads(history_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []

    records = payload.get("records", payload) if isinstance(payload, dict) else payload
    return records if isinstance(records, list) else []


def save_history_records(records: list[dict[str, Any]], path: Path | None = None) -> list[dict[str, Any]]:
    """Persist frontend history records atomically and return the saved records."""
    history_file = path or DEFAULT_HISTORY_FILE
    history_file.parent.mkdir(parents=True, exist_ok=True)

    safe_records = records if isinstance(records, list) else []
    temp_file = history_file.with_suffix(f"{history_file.suffix}.tmp")
    temp_file.write_text(
        json.dumps({"records": safe_records}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temp_file.replace(history_file)
    return safe_records
