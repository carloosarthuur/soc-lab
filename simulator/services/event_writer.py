
import json
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[2]
EVENTS_FILE = BASE_DIR / "events" / "simulated_events.jsonl"


def write_event(event):
    """Grava um evento no arquivo JSONL."""

    EVENTS_FILE.parent.mkdir(parents=True, exist_ok=True)

    with EVENTS_FILE.open("a", encoding="utf-8") as file:
        file.write(json.dumps(event) + "\n")
        file.flush()
