from threading import Event

import pytest
from fastapi.testclient import TestClient

from simulator.api import create_app
from simulator.core.run_manager import RunManager

ACTION = {"Authorization": "Bearer action-test"}


@pytest.fixture
def api(monkeypatch, make_flow, make_scenario):
    monkeypatch.setattr("simulator.core.run_manager.load_runs", lambda: {})
    monkeypatch.setattr("simulator.core.run_manager.save_runs", lambda runs: None)
    written = []
    first = Event()
    second = Event()

    def write(event):
        written.append(event)
        (first if event["user"]["name"] == "a" else second).set()

    monkeypatch.setattr("simulator.core.engine.write_event", write)
    event = {"delay": 0, "source_ip": "192.0.2.1", "user": "a", "outcome": "failure"}
    a = make_flow("a", [event, dict(event, delay=60)], transitions={"correct": "b"})
    b = make_flow("b", [dict(event, user="b"), dict(event, user="b", delay=60)],
                  transitions={"correct": None})
    scenario = make_scenario([a, b])
    manager = RunManager()
    app = create_app(manager, action_token="action-test")
    with TestClient(app) as client:
        yield client, manager, first, second, written, scenario


def start(client, manager, first, scenario):
    manager.start(scenario)
    assert first.wait(2)
    return client.get("/run/status", headers=ACTION).json()


def test_health_and_idle(api):
    client, *_ = api
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/run/status", headers=ACTION).json() == {
        "status": "idle", "run_id": None, "flow_id": None, "accepting_actions": False}


def test_permissions(api):
    client, *_ = api
    assert client.get("/run/status").status_code == 401
    assert client.post("/run/start", headers=ACTION, json={}).status_code == 404
    assert client.post("/run/stop", headers=ACTION).status_code == 404
    assert client.post("/run/action", json={"run_id": "x", "flow_id": "x", "answer": "yes"}).status_code == 401


def test_action_transition_and_completion(api):
    client, manager, first, second, written, scenario = api
    state = start(client, manager, first, scenario)
    assert state["accepting_actions"] is True
    payload = {"run_id": state["run_id"], "flow_id": state["flow_id"], "answer": "wrong"}
    assert client.post("/run/action", headers=ACTION, json=payload).json() == {"accepted": True, "action": "stay"}
    assert len(written) == 1
    payload["answer"] = "yes"
    assert client.post("/run/action", headers=ACTION, json=payload).json() == {"accepted": True, "action": "transition_requested"}
    assert second.wait(2)
    assert client.post("/run/action", headers=ACTION, json=payload).json()["reason"] == "flow_mismatch"
    state = client.get("/run/status", headers=ACTION).json()
    payload["flow_id"] = state["flow_id"]
    assert client.post("/run/action", headers=ACTION, json=payload).json()["action"] == "run_completed"
    manager.wait()
    assert client.get("/run/status", headers=ACTION).json()["status"] == "completed"
    assert len(written) == 2


def test_stop_and_reject_late_action(api):
    client, manager, first, _, _, scenario = api
    state = start(client, manager, first, scenario)
    manager.stop()
    manager.wait()
    assert client.get("/run/status", headers=ACTION).json()["status"] == "stopped"
    assert client.post("/run/action", headers=ACTION, json={"run_id": state["run_id"], "flow_id": state["flow_id"], "answer": "yes"}).json()["reason"] == "run_not_running"


def test_invalid_payload(api):
    client, *_ = api
    assert client.post("/run/action", headers=ACTION, json={"run_id": "x"}).status_code == 422


def test_action_token_required(monkeypatch, api):
    monkeypatch.delenv("SOC_ACTION_TOKEN", raising=False)
    with pytest.raises(RuntimeError):
        create_app(api[1])
