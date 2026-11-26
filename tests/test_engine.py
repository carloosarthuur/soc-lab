from threading import Event, Lock, Thread

from simulator.core.engine import run_flow


def _occurrence(user="tester", outcome="failure", delay=0):
    return {
        "delay": delay,
        "user": user,
        "source_ip": "203.0.113.10",
        "outcome": outcome,
    }


def test_engine_generates_all_events(make_flow, monkeypatch):
    written = []
    monkeypatch.setattr("simulator.core.engine.create_event", lambda item: {"@timestamp": "t", **item})
    monkeypatch.setattr("simulator.core.engine.write_event", written.append)
    finished = Event()

    result = run_flow(
        make_flow(events=[_occurrence(), _occurrence(user="second")]),
        Event(), Event(), Lock(), Event(), finished,
    )

    assert result == "completed"
    assert len(written) == 2
    assert finished.is_set()


def test_engine_empty_flow_finishes_immediately(make_flow):
    finished = Event()
    result = run_flow(make_flow(events=[]), Event(), Event(), Lock(), Event(), finished)
    assert result == "completed"
    assert finished.is_set()


def test_engine_flow_interruption_preserves_already_written_events(make_flow, monkeypatch):
    written = []
    first_written = Event()

    def fake_write(event):
        written.append(event)
        first_written.set()

    monkeypatch.setattr("simulator.core.engine.create_event", lambda item: {"@timestamp": "t", **item})
    monkeypatch.setattr("simulator.core.engine.write_event", fake_write)
    flow_stop = Event()
    finished = Event()
    flow = make_flow(events=[_occurrence(), _occurrence(user="must_not_appear", delay=20)])

    result_holder = []
    thread = Thread(target=lambda: result_holder.append(
        run_flow(flow, Event(), flow_stop, Lock(), Event(), finished)
    ))
    thread.start()
    assert first_written.wait(2), "Engine não gerou o primeiro evento"
    flow_stop.set()
    thread.join(2)

    assert not thread.is_alive()
    assert result_holder == ["interrupted"]
    assert len(written) == 1
    assert written[0]["user"] == "tester"
    assert not finished.is_set()


def test_engine_run_interruption_stops_generation(make_flow, monkeypatch):
    written = []
    monkeypatch.setattr("simulator.core.engine.create_event", lambda item: {"@timestamp": "t", **item})
    monkeypatch.setattr("simulator.core.engine.write_event", written.append)
    run_stop = Event()
    run_stop.set()
    finished = Event()

    result = run_flow(make_flow(events=[_occurrence()]), run_stop, Event(), Lock(), Event(), finished)
    assert result == "stopped"
    assert written == []
    assert not finished.is_set()


def test_engine_interruption_during_delay_is_prompt(make_flow, monkeypatch):
    monkeypatch.setattr("simulator.core.engine.create_event", lambda item: {"@timestamp": "t", **item})
    monkeypatch.setattr("simulator.core.engine.write_event", lambda event: None)
    flow_stop = Event()
    finished = Event()
    flow = make_flow(events=[_occurrence(delay=30)])
    results = []
    thread = Thread(target=lambda: results.append(
        run_flow(flow, Event(), flow_stop, Lock(), Event(), finished)
    ))
    thread.start()
    flow_stop.set()
    thread.join(2)
    assert not thread.is_alive()
    assert results == ["interrupted"]


def test_engine_propagates_writer_error(make_flow, monkeypatch):
    monkeypatch.setattr("simulator.core.engine.create_event", lambda item: {"@timestamp": "t", **item})

    def fail_write(_event):
        raise OSError("disk unavailable")

    monkeypatch.setattr("simulator.core.engine.write_event", fail_write)
    finished = Event()
    try:
        run_flow(make_flow(events=[_occurrence()]), Event(), Event(), Lock(), Event(), finished)
    except OSError as error:
        assert str(error) == "disk unavailable"
    else:
        raise AssertionError("Erro do writer deveria ser propagado")
    assert not finished.is_set()


def test_create_event_defaults_keep_original_ssh_event():
    from simulator.core.engine import create_event

    event = create_event({
        "user": "admin", "source_ip": "203.0.113.50", "outcome": "failure",
    })

    assert event["event"] == {
        "kind": "event",
        "category": ["authentication"],
        "type": ["start"],
        "action": "ssh_login",
        "outcome": "failure",
        "dataset": "soc.authentication",
        "provider": "sshd",
    }
    assert event["host"] == {"name": "linux-server-01"}
    assert event["source"] == {"ip": "203.0.113.50"}
    assert event["user"] == {"name": "admin"}
    assert event["message"] == "SSH login failure for user admin from 203.0.113.50"


def test_create_event_accepts_custom_fields():
    from simulator.core.engine import create_event

    event = create_event({
        "user": "svc", "source_ip": "10.0.0.5", "outcome": "success",
        "host": "web-01", "action": "process_start", "dataset": "soc.process",
        "provider": "auditd", "category": "process", "type": ["start"],
    })

    assert event["host"]["name"] == "web-01"
    assert event["event"]["action"] == "process_start"
    assert event["event"]["dataset"] == "soc.process"
    assert event["event"]["provider"] == "auditd"
    assert event["event"]["category"] == ["process"]
    assert event["message"] == "process_start success for user svc from 10.0.0.5"


def test_create_event_custom_message_overrides_default():
    from simulator.core.engine import create_event

    event = create_event({
        "user": "u", "source_ip": "10.0.0.1", "outcome": "success",
        "message": "mensagem personalizada",
    })

    assert event["message"] == "mensagem personalizada"
