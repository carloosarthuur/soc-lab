import json
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[2]
RUNS_FILE = BASE_DIR / "simulator" / "runs" / "history.json"


def load_runs(*, path=None):
    """Carrega o histórico de execuções."""

    path = RUNS_FILE if path is None else Path(path)
    if not path.exists():
        return {}

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_runs(runs, *, path=None):
    """Salva o histórico de execuções."""

    path = RUNS_FILE if path is None else Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    temp_file = path.with_suffix(".tmp")

    with temp_file.open("w", encoding="utf-8") as file:
        json.dump(runs, file, indent=4, ensure_ascii=False)

    temp_file.replace(path)
