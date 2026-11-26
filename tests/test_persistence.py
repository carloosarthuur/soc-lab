import json

from simulator.services import event_writer, run_repository


def test_run_repository_saves_and_loads_history(tmp_path, monkeypatch):
    history_file = tmp_path / "history.json"
    monkeypatch.setattr(run_repository, "RUNS_FILE", history_file)
    runs = {"run-test": {"status": "completed", "scenario_id": "scenario-test"}}

    run_repository.save_runs(runs)

    assert history_file.exists()
    assert run_repository.load_runs() == runs
    assert not history_file.with_suffix(".tmp").exists()


def test_run_repository_returns_empty_dict_when_history_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(run_repository, "RUNS_FILE", tmp_path / "missing.json")
    assert run_repository.load_runs() == {}


def test_event_writer_appends_jsonl_without_touching_project_events(tmp_path, monkeypatch):
    events_file = tmp_path / "events.jsonl"
    monkeypatch.setattr(event_writer, "EVENTS_FILE", events_file)
    first = {"event": "first", "value": 1}
    second = {"event": "second", "value": 2}

    event_writer.write_event(first)
    event_writer.write_event(second)

    lines = events_file.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in lines] == [first, second]
