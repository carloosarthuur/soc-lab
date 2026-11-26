import pytest
from threading import Event

from simulator.core.flow_controller import FlowController


def test_controller_initializes(make_flow):
    flow = make_flow("flow_a")
    controller = FlowController("run-1", [flow], "flow_a")
    assert controller.status == "running"
    assert controller.get_current_flow() is flow
    assert isinstance(controller.get_flow_stop_event(), Event)


def test_controller_rejects_empty_run_id(make_flow):
    with pytest.raises(ValueError):
        FlowController("", [make_flow()], "flow_a")


def test_controller_rejects_empty_flows():
    with pytest.raises(ValueError):
        FlowController("run-1", [], "flow_a")


def test_controller_rejects_duplicate_flow_ids(make_flow):
    with pytest.raises(ValueError, match="duplicado"):
        FlowController("run-1", [make_flow("same"), make_flow("same")], "same")


def test_controller_rejects_missing_initial_flow(make_flow):
    with pytest.raises(ValueError, match="inicial"):
        FlowController("run-1", [make_flow("flow_a")], "missing")


def test_controller_rejects_missing_transition_destination(make_flow):
    flow = make_flow("flow_a", transitions={"correct": "missing"})
    with pytest.raises(ValueError, match="Destino"):
        FlowController("run-1", [flow], "flow_a")


def test_incorrect_keeps_current_flow(make_flow):
    flow = make_flow("flow_a", transitions={"correct": None})
    controller = FlowController("run-1", [flow], "flow_a")
    result = controller.handle_result("run-1", "flow_a", "incorrect")
    assert result == {"accepted": True, "action": "stay"}
    assert controller.current_flow_id == "flow_a"
    assert not controller.get_flow_stop_event().is_set()


def test_correct_requests_transition_and_advance(make_flow):
    first = make_flow("flow_a", transitions={"correct": "flow_b"})
    second = make_flow("flow_b")
    controller = FlowController("run-1", [first, second], "flow_a")
    old_stop_event = controller.get_flow_stop_event()

    result = controller.handle_result("run-1", "flow_a", "correct")
    assert result["action"] == "transition_requested"
    assert old_stop_event.is_set()
    assert controller.current_flow_id == "flow_a"

    assert controller.advance() is second
    assert controller.current_flow_id == "flow_b"
    assert controller.get_flow_stop_event() is not old_stop_event
    assert not controller.get_flow_stop_event().is_set()


def test_controller_rejects_wrong_run_and_flow(make_flow):
    flow = make_flow("flow_a", transitions={"correct": None})
    controller = FlowController("run-1", [flow], "flow_a")
    assert controller.handle_result("other", "flow_a", "correct")["reason"] == "run_mismatch"
    assert controller.handle_result("run-1", "old_flow", "correct")["reason"] == "flow_mismatch"


def test_controller_rejects_second_result_while_transition_pending(make_flow):
    first = make_flow("flow_a", transitions={"correct": "flow_b"})
    second = make_flow("flow_b")
    controller = FlowController("run-1", [first, second], "flow_a")
    controller.handle_result("run-1", "flow_a", "correct")
    result = controller.handle_result("run-1", "flow_a", "incorrect")
    assert result == {"accepted": False, "reason": "transition_pending"}


def test_complete_ends_run(make_flow):
    controller = FlowController("run-1", [make_flow()], "flow_a")
    result = controller.handle_result("run-1", "flow_a", "complete")
    assert result["action"] == "run_completed"
    assert controller.status == "completed"
    assert controller.get_current_flow() is None


def test_timeout_without_transition_ends_run(make_flow):
    controller = FlowController("run-1", [make_flow()], "flow_a")
    result = controller.handle_result("run-1", "flow_a", "timeout")
    assert result["action"] == "run_completed"
    assert result["reason"] == "timeout_no_transition"
    assert controller.status == "completed"


def test_timeout_with_transition_advances(make_flow):
    first = make_flow("flow_a", transitions={"timeout": "flow_b"})
    second = make_flow("flow_b")
    controller = FlowController("run-1", [first, second], "flow_a")
    result = controller.handle_result("run-1", "flow_a", "timeout")
    assert result["action"] == "transition_requested"
    assert controller.advance() is second


def test_unknown_result_without_transition_stays_in_flow(make_flow):
    controller = FlowController("run-1", [make_flow()], "flow_a")
    result = controller.handle_result("run-1", "flow_a", "unmapped")
    assert result == {"accepted": True, "action": "stay", "reason": "no_transition"}
    assert controller.current_flow_id == "flow_a"
