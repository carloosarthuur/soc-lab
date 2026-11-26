import json
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[2]
RUNS_FILE = BASE_DIR / "simulator" / "runs" / "history.json"


def load_runs():
    """Carrega o histórico de execuções."""

    if not RUNS_FILE.exists():
        return {}

    with RUNS_FILE.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_runs(runs):
    """Salva o histórico de execuções."""

    RUNS_FILE.parent.mkdir(parents=True, exist_ok=True)

    temp_file = RUNS_FILE.with_suffix(".tmp")

    with temp_file.open("w", encoding="utf-8") as file:
        json.dump(runs, file, indent=4, ensure_ascii=False)

    temp_file.replace(RUNS_FILE)
