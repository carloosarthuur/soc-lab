import pytest

from simulator.core.evaluator import Evaluator


def test_evaluator_correct_answer(make_flow):
    flow = make_flow(evaluation={"type": "automatic", "expected": {"action": "block"}})
    assert Evaluator().evaluate(flow, {"action": "block"}) == "correct"


def test_evaluator_incorrect_answer(make_flow):
    flow = make_flow(evaluation={"type": "automatic", "expected": "block"})
    assert Evaluator().evaluate(flow, "allow") == "incorrect"


def test_evaluator_rejects_missing_expected_value(make_flow):
    flow = make_flow(evaluation={"type": "automatic"})
    with pytest.raises(ValueError, match="Critérios"):
        Evaluator().evaluate(flow, "anything")


def test_evaluator_returns_manual_for_manual_type(make_flow):
    flow = make_flow(evaluation={"type": "manual"})
    assert Evaluator().evaluate(flow, "anything") == "manual"


def test_evaluator_does_not_coerce_answer_types(make_flow):
    flow = make_flow(evaluation={"type": "automatic", "expected": 1})
    assert Evaluator().evaluate(flow, "1") == "incorrect"
