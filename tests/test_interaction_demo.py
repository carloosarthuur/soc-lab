from threading import Event
from concurrent.futures import ThreadPoolExecutor

from simulator.core.run_manager import RunManager
from simulator.scenarios.interaction_demo import SCENARIO


def test_demo_actions(monkeypatch):
    monkeypatch.setattr("simulator.core.run_manager.load_runs", lambda: {})
    monkeypatch.setattr("simulator.core.run_manager.save_runs", lambda runs: None)
    first, second = Event(), Event()
    written = []

    def write(event):
        written.append(event)
        if event["event"]["action"] == "ip_blocked":
            second.set()
        else:
            first.set()

    monkeypatch.setattr("simulator.core.engine.write_event", write)
    manager = RunManager()
    manager.start(SCENARIO)
    try:
        assert first.wait(2)
        state = manager.get_public_status()
        run_id, flow_id = state["run_id"], state["flow_id"]
        for _ in range(3):
            assert manager.submit_result(run_id, flow_id, "wrong")["action"] == "stay"
        assert len(written) == 1
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: manager.submit_result(run_id, flow_id, "block_ip:203.0.113.50"), range(2)))
        assert sum(r.get("action") == "transition_requested" for r in results) == 1
        assert second.wait(2)
        assert manager.submit_result(run_id, flow_id, "block_ip:203.0.113.50")["reason"] == "flow_mismatch"
        assert manager.submit_result(run_id, "demo_containment", "confirm_containment")["action"] == "run_completed"
        manager.wait()
        assert manager.get_status() == "completed"
        assert [e["event"]["action"] for e in written] == ["ssh_login", "ip_blocked"]
        assert manager.submit_result(run_id, "demo_containment", "confirm_containment")["reason"] == "run_not_running"
    finally:
        manager.stop()
        manager.wait()
