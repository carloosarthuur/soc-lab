from threading import Event

import pytest

from simulator.core.run_manager import RunManager


@pytest.fixture
def isolated_manager(monkeypatch):
    saved = []
    monkeypatch.setattr("simulator.core.run_manager.load_runs", lambda: {})
    monkeypatch.setattr("simulator.core.run_manager.save_runs", lambda runs: saved.append(dict(runs)))
    return RunManager(), saved


def test_start_marks_run_running(isolated_manager, make_flow, make_scenario, monkeypatch):
    manager, _ = isolated_manager
    monkeypatch.setattr("simulator.core.run_manager.run_flow", lambda *args: "stopped")
    manager.start(make_scenario([make_flow()]))
    manager.wait()
    assert manager.run_info["run_id"].startswith("run-")
    assert manager.get_status() == "stopped"
    assert manager.run_info["finished_at"] is not None


def test_rejects_second_run_while_first_thread_alive(isolated_manager, make_flow, make_scenario, monkeypatch):
    manager, _ = isolated_manager
    entered = Event()
    release = Event()

    def blocked_run(_flow, _run_stop, _flow_stop, lock, started, _finished):
        with lock:
            started.set()
        entered.set()
        release.wait(2)
        return "stopped"

    monkeypatch.setattr("simulator.core.run_manager.run_flow", blocked_run)
    manager.start(make_scenario([make_flow()]))
    assert entered.wait(2)
    with pytest.raises(RuntimeError):
        manager.start(make_scenario([make_flow("flow_b")]))
    release.set()
    manager.wait()


def test_incorrect_answer_keeps_run_active(isolated_manager, make_flow, make_scenario, monkeypatch):
    manager, _ = isolated_manager
    entered = Event()
    release = Event()

    def blocked_run(_flow, _run_stop, _flow_stop, lock, started, _finished):
        with lock:
            started.set()
        entered.set()
        release.wait(2)
        return "stopped"

    monkeypatch.setattr("simulator.core.run_manager.run_flow", blocked_run)
    flow = make_flow(transitions={"correct": None})
    manager.start(make_scenario([flow]))
    assert entered.wait(2)
    response = manager.submit_result(manager.run_info["run_id"], "flow_a", "no")
    assert response == {"accepted": True, "action": "stay"}
    assert manager.get_status() == "running"
    release.set()
    manager.wait()


def test_rejects_wrong_run_and_flow_ids(isolated_manager, make_flow, make_scenario, monkeypatch):
    manager, _ = isolated_manager
    entered = Event()
    release = Event()

    def blocked_run(_flow, _run_stop, _flow_stop, lock, started, _finished):
        with lock:
            started.set()
        entered.set()
        release.wait(2)
        return "stopped"

    monkeypatch.setattr("simulator.core.run_manager.run_flow", blocked_run)
    manager.start(make_scenario([make_flow()]))
    assert entered.wait(2)
    run_id = manager.run_info["run_id"]
    assert manager.submit_result("wrong-run", "flow_a", "yes")["reason"] == "run_mismatch"
    assert manager.submit_result(run_id, "old-flow", "yes")["reason"] == "flow_mismatch"
    release.set()
    manager.wait()


def test_rejects_response_after_flow_finished(isolated_manager, make_flow, make_scenario, monkeypatch):
    manager, _ = isolated_manager

    def completed_run(_flow, _run_stop, _flow_stop, lock, started, finished):
        with lock:
            started.set()
            finished.set()
        return "completed"

    monkeypatch.setattr("simulator.core.run_manager.run_flow", completed_run)
    flow = make_flow(transitions={"correct": None})
    manager.start(make_scenario([flow]))
    manager.wait()
    response = manager.submit_result(manager.run_info["run_id"], "flow_a", "yes")
    assert response == {"accepted": False, "reason": "run_not_running"}


def test_manual_evaluation_is_deferred(isolated_manager, make_flow, make_scenario, monkeypatch):
    manager, _ = isolated_manager
    entered = Event()
    release = Event()

    def blocked_run(_flow, _run_stop, _flow_stop, lock, started, _finished):
        with lock:
            started.set()
        entered.set()
        release.wait(2)
        return "stopped"

    monkeypatch.setattr("simulator.core.run_manager.run_flow", blocked_run)
    flow = make_flow(evaluation={"type": "manual"})
    manager.start(make_scenario([flow]))
    assert entered.wait(2)
    response = manager.submit_result(manager.run_info["run_id"], "flow_a", "anything")
    assert response == {"accepted": False, "reason": "manual_evaluation_required"}
    release.set()
    manager.wait()


def test_stop_marks_run_stopped(isolated_manager, make_flow, make_scenario, monkeypatch):
    manager, _ = isolated_manager
    entered = Event()
    release = Event()

    def blocked_run(_flow, _run_stop, _flow_stop, lock, started, _finished):
        with lock:
            started.set()
        entered.set()
        release.wait(2)
        return "stopped"

    monkeypatch.setattr("simulator.core.run_manager.run_flow", blocked_run)
    manager.start(make_scenario([make_flow()]))
    assert entered.wait(2)
    manager.stop()
    release.set()
    manager.wait()
    assert manager.get_status() == "stopped"


def test_engine_error_marks_run_error_and_saves_history(isolated_manager, make_flow, make_scenario, monkeypatch):
    manager, saved = isolated_manager

    def fail_run(*_args):
        raise OSError("simulated writer failure")

    monkeypatch.setattr("simulator.core.run_manager.run_flow", fail_run)
    manager.start(make_scenario([make_flow()]))
    manager.wait()
    assert manager.get_status() == "error"
    assert manager.run_info["status"] == "error"
    assert manager.run_info["finished_at"] is not None
    assert saved[-1][manager.run_info["run_id"]]["status"] == "error"


def test_new_run_can_start_after_previous_finishes(isolated_manager, make_flow, make_scenario, monkeypatch):
    manager, _ = isolated_manager
    monkeypatch.setattr("simulator.core.run_manager.run_flow", lambda *args: "stopped")
    manager.start(make_scenario([make_flow("flow_a")]))
    manager.wait()
    first_id = manager.run_info["run_id"]
    manager.start(make_scenario([make_flow("flow_b")]))
    manager.wait()
    assert manager.run_info["run_id"] != first_id
    assert manager.get_status() == "stopped"


def test_rejects_answer_after_stop_is_requested(isolated_manager, make_flow, make_scenario, monkeypatch):
    manager, _ = isolated_manager
    entered = Event()
    release = Event()

    def blocked_run(_flow, _run_stop, _flow_stop, lock, started, _finished):
        with lock:
            started.set()
        entered.set()
        release.wait(2)
        return "stopped"

    monkeypatch.setattr("simulator.core.run_manager.run_flow", blocked_run)
    manager.start(make_scenario([make_flow()]))
    assert entered.wait(2)
    manager.stop()
    response = manager.submit_result(manager.run_info["run_id"], "flow_a", "yes")
    assert response == {"accepted": False, "reason": "run_not_running"}
    release.set()
    manager.wait()


def test_rejects_answer_before_engine_starts_then_accepts_during_execution(
    isolated_manager, make_flow, make_scenario, monkeypatch
):
    manager, _ = isolated_manager
    wrapper_entered = Event()
    allow_engine = Event()
    first_event_written = Event()
    original_run_flow = __import__("simulator.core.run_manager", fromlist=["run_flow"]).run_flow

    def delayed_engine_start(*args):
        wrapper_entered.set()
        assert allow_engine.wait(2)
        return original_run_flow(*args)

    def signal_first_event(event):
        first_event_written.set()

    monkeypatch.setattr("simulator.core.run_manager.run_flow", delayed_engine_start)
    monkeypatch.setattr("simulator.core.engine.write_event", signal_first_event)
    flow = make_flow(events=[{
        "delay": 20,
        "user": "tester",
        "source_ip": "203.0.113.50",
        "outcome": "failure",
    }], transitions={"correct": None})

    manager.start(make_scenario([flow]))
    assert wrapper_entered.wait(2)
    run_id = manager.run_info["run_id"]
    before_start = manager.submit_result(run_id, "flow_a", "yes")
    assert before_start == {"accepted": False, "reason": "flow_not_started"}

    allow_engine.set()
    assert manager.flow_started_event.wait(2)
    during_execution = manager.submit_result(run_id, "flow_a", "yes")
    assert during_execution == {"accepted": True, "action": "run_completed"}
    manager.wait()
    assert manager.get_status() == "completed"
