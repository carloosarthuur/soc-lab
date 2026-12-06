
import json
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[2]
EVENTS_FILE = BASE_DIR / "events" / "simulated_events.jsonl"


def write_event(event, *, path=None):
    """Grava um evento no arquivo JSONL."""

    path = EVENTS_FILE if path is None else Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(event) + "\n")
        file.flush()
