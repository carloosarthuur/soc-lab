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


def test_concurrent_start_accepts_only_one_run(isolated_manager, make_flow, make_scenario, monkeypatch):
    from threading import Barrier, Thread
    manager, _ = isolated_manager
    release = Event()
    barrier = Barrier(3)
    results = []
    scenario = make_scenario([make_flow()])

    def blocked_engine(*args):
        release.wait(3)
        return "stopped"

    def start():
        barrier.wait(3)
        try:
            manager.start(scenario)
            results.append("started")
        except RuntimeError:
            results.append("rejected")

    monkeypatch.setattr("simulator.core.run_manager.run_flow", blocked_engine)
    threads = [Thread(target=start) for _ in range(2)]
    for thread in threads:
        thread.start()
    try:
        barrier.wait(3)
        for thread in threads:
            thread.join(3)
        assert sorted(results) == ["rejected", "started"]
    finally:
        release.set()
        manager.wait()


def test_failed_initial_save_does_not_leave_run_active(isolated_manager, make_flow, make_scenario, monkeypatch):
    manager, _ = isolated_manager
    scenario = make_scenario([make_flow()])

    def fail_save(_runs):
        raise OSError("disk failure")

    monkeypatch.setattr("simulator.core.run_manager.save_runs", fail_save)
    with pytest.raises(OSError):
        manager.start(scenario)
    assert manager.get_status() == "error"
    assert manager.get_run_info()["finished_at"] is not None
    assert manager.runs == {}
    monkeypatch.setattr("simulator.core.run_manager.save_runs", lambda _: None)
    monkeypatch.setattr("simulator.core.run_manager.run_flow", lambda *args: "stopped")
    manager.start(scenario)
    manager.wait()
    assert manager.get_status() == "stopped"


def test_failed_final_save_reports_error(isolated_manager, make_flow, make_scenario, monkeypatch):
    manager, _ = isolated_manager
    calls = []

    def save(_runs):
        calls.append(1)
        if len(calls) == 2:
            raise OSError("disk failure")

    monkeypatch.setattr("simulator.core.run_manager.save_runs", save)
    manager.start(make_scenario([make_flow()]))
    manager.wait()
    assert manager.get_status() == "error"
    assert manager.get_run_info()["status"] == "error"


def test_run_info_is_a_snapshot(isolated_manager, make_flow, make_scenario):
    manager, _ = isolated_manager
    manager.start(make_scenario([make_flow()]))
    manager.wait()
    info = manager.get_run_info()
    info["status"] = "modified"
    assert manager.get_run_info()["status"] == "completed"


def test_pending_transition_rejected_before_evaluation(isolated_manager, make_flow, make_scenario, monkeypatch):
    manager, _ = isolated_manager
    entered, release = Event(), Event()
    calls = []

    def engine(flow, _run_stop, _flow_stop, lock, started, finished):
        with lock:
            started.set()
            if flow.id == "b":
                finished.set()
                return "completed"
        entered.set()
        release.wait(3)
        return "interrupted"

    def evaluate(_flow, _answer):
        calls.append(1)
        return "correct"

    monkeypatch.setattr("simulator.core.run_manager.run_flow", engine)
    monkeypatch.setattr(manager.evaluator, "evaluate", evaluate)
    manager.start(make_scenario([make_flow(transitions={"correct": "b"}), make_flow("b")]))
    try:
        assert entered.wait(2)
        run_id = manager.get_run_info()["run_id"]
        assert manager.submit_result(run_id, "flow_a", "yes")["action"] == "transition_requested"
        assert manager.submit_result(run_id, "flow_a", "yes") == {"accepted": False, "reason": "transition_pending"}
        assert calls == [1]
    finally:
        release.set()
        manager.wait()
