from threading import Event

from simulator.core.run_manager import RunManager


def _event(user, delay=0):
    return {
        "delay": delay,
        "user": user,
        "source_ip": "203.0.113.50",
        "outcome": "failure",
    }


def _patch_persistence(monkeypatch):
    monkeypatch.setattr("simulator.core.run_manager.load_runs", lambda: {})
    monkeypatch.setattr("simulator.core.run_manager.save_runs", lambda _runs: None)


def test_integrated_partial_generation_transition_then_timeout(
    monkeypatch, make_flow, make_scenario
):
    _patch_persistence(monkeypatch)
    written = []
    first_a_event = Event()
    b_event = Event()

    def fake_write(event):
        written.append(event)
        user = event["user"]["name"]
        if user == "a1":
            first_a_event.set()
        if user == "b1":
            b_event.set()

    monkeypatch.setattr("simulator.core.engine.write_event", fake_write)
    manager = RunManager()

    flow_a = make_flow(
        "flow_a",
        events=[_event("a1"), _event("a2", delay=20), _event("a3")],
        transitions={"correct": "flow_b"},
    )
    flow_b = make_flow("flow_b", events=[_event("b1")], transitions={})

    manager.start(make_scenario([flow_a, flow_b]))
    assert first_a_event.wait(2), "Primeiro evento do fluxo A não foi gerado"

    response = manager.submit_result(
        manager.run_info["run_id"], "flow_a", "yes"
    )
    assert response["action"] == "transition_requested"
    assert b_event.wait(2), "Fluxo B não gerou seu evento"
    manager.wait()

    users = [event["user"]["name"] for event in written]
    assert users == ["a1", "b1"]
    assert manager.get_status() == "completed"
    assert manager.run_info["status"] == "completed"


def test_integrated_incorrect_then_correct_transition(monkeypatch, make_flow, make_scenario):
    _patch_persistence(monkeypatch)
    first_event = Event()
    second_flow_event = Event()
    written = []

    def fake_write(event):
        written.append(event)
        user = event["user"]["name"]
        if user == "a1":
            first_event.set()
        if user == "b1":
            second_flow_event.set()

    monkeypatch.setattr("simulator.core.engine.write_event", fake_write)
    manager = RunManager()
    flow_a = make_flow(
        "flow_a",
        events=[_event("a1"), _event("a2", delay=20)],
        transitions={"correct": "flow_b"},
    )
    flow_b = make_flow("flow_b", events=[_event("b1")])
    manager.start(make_scenario([flow_a, flow_b]))
    assert first_event.wait(2)

    run_id = manager.run_info["run_id"]
    incorrect = manager.submit_result(run_id, "flow_a", "wrong")
    assert incorrect == {"accepted": True, "action": "stay"}

    correct = manager.submit_result(run_id, "flow_a", "yes")
    assert correct["action"] == "transition_requested"
    assert second_flow_event.wait(2)
    manager.wait()

    assert [event["user"]["name"] for event in written] == ["a1", "b1"]
    assert manager.get_status() == "completed"


def test_integrated_three_flow_chain(monkeypatch, make_flow, make_scenario):
    _patch_persistence(monkeypatch)
    written = []
    flow_events = {name: Event() for name in ("a", "b", "c")}

    def fake_write(event):
        written.append(event)
        flow_events[event["user"]["name"]].set()

    monkeypatch.setattr("simulator.core.engine.write_event", fake_write)
    manager = RunManager()
    a = make_flow(
        "a", events=[_event("a"), _event("a_tail", delay=20)],
        transitions={"correct": "b"}
    )
    b = make_flow(
        "b", events=[_event("b"), _event("b_tail", delay=20)],
        transitions={"correct": "c"}
    )
    c = make_flow("c", events=[_event("c")], transitions={})
    manager.start(make_scenario([a, b, c]))

    assert flow_events["a"].wait(2)
    run_id = manager.run_info["run_id"]
    assert manager.submit_result(run_id, "a", "yes")["action"] == "transition_requested"
    assert flow_events["b"].wait(2)
    assert manager.submit_result(run_id, "b", "yes")["action"] == "transition_requested"
    assert flow_events["c"].wait(2)
    manager.wait()

    assert [event["user"]["name"] for event in written] == ["a", "b", "c"]
    assert manager.get_status() == "completed"


def test_integrated_timeout_transition(monkeypatch, make_flow, make_scenario):
    _patch_persistence(monkeypatch)
    written = []
    next_event = Event()

    def fake_write(event):
        written.append(event)
        if event["user"]["name"] == "next":
            next_event.set()

    monkeypatch.setattr("simulator.core.engine.write_event", fake_write)
    manager = RunManager()
    first = make_flow("first", events=[], transitions={"timeout": "second"})
    second = make_flow("second", events=[_event("next")])
    manager.start(make_scenario([first, second]))
    assert next_event.wait(2)
    manager.wait()
    assert [event["user"]["name"] for event in written] == ["next"]
    assert manager.get_status() == "completed"


def test_integrated_run_stop_during_event_delay(monkeypatch, make_flow, make_scenario):
    _patch_persistence(monkeypatch)
    written = []
    monkeypatch.setattr("simulator.core.engine.write_event", written.append)
    manager = RunManager()
    flow = make_flow("flow_a", events=[_event("not_written", delay=20)])
    engine_started = Event()
    original_run_flow = __import__("simulator.core.run_manager", fromlist=["run_flow"]).run_flow

    def tracked_run_flow(*args):
        engine_started.set()
        return original_run_flow(*args)

    monkeypatch.setattr("simulator.core.run_manager.run_flow", tracked_run_flow)
    manager.start(make_scenario([flow]))
    assert engine_started.wait(2)
    manager.stop()
    manager.wait()
    assert manager.get_status() == "stopped"
    assert written == []


def test_response_racing_with_last_event_is_rejected_after_completion(
    monkeypatch, make_flow, make_scenario
):
    _patch_persistence(monkeypatch)
    writer_entered = Event()
    release_writer = Event()
    written = []

    def blocking_write(event):
        written.append(event)
        writer_entered.set()
        assert release_writer.wait(2), "Writer de teste não foi liberado"

    monkeypatch.setattr("simulator.core.engine.write_event", blocking_write)
    manager = RunManager()
    flow = make_flow("flow_a", events=[_event("last")], transitions={"correct": None})
    manager.start(make_scenario([flow]))

    assert writer_entered.wait(2), "Engine não chegou à gravação do último evento"
    response_holder = []
    response_thread = __import__("threading").Thread(
        target=lambda: response_holder.append(
            manager.submit_result(manager.run_info["run_id"], "flow_a", "yes")
        )
    )
    response_thread.start()

    # write_event está sendo executado sob o mesmo lock usado por submit_result.
    release_writer.set()
    response_thread.join(2)
    manager.wait()

    assert not response_thread.is_alive()
    assert len(response_holder) == 1
    assert response_holder[0]["accepted"] is False
    assert response_holder[0]["reason"] in {
        "flow_already_finished",
        "run_not_running",
    }
    assert len(written) == 1
    assert manager.get_status() == "completed"


def test_integrated_correct_with_terminal_transition_completes_run(
    monkeypatch, make_flow, make_scenario
):
    _patch_persistence(monkeypatch)
    first_event = Event()
    written = []

    def fake_write(event):
        written.append(event)
        if event["user"]["name"] == "first":
            first_event.set()

    monkeypatch.setattr("simulator.core.engine.write_event", fake_write)
    manager = RunManager()
    terminal_flow = make_flow(
        "terminal",
        events=[_event("first"), _event("must_not_be_written", delay=20)],
        transitions={"correct": None},
    )
    manager.start(make_scenario([terminal_flow]))
    assert first_event.wait(2)
    response = manager.submit_result(manager.run_info["run_id"], "terminal", "yes")
    assert response == {"accepted": True, "action": "run_completed"}
    manager.wait()

    assert [event["user"]["name"] for event in written] == ["first"]
    assert manager.get_status() == "completed"
