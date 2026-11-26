import pytest

from simulator.core.flow import SimulationFlow


def test_flow_valid_creation():
    flow = SimulationFlow("flow_a", [], {"type": "automatic"}, {"correct": None})
    assert flow.id == "flow_a"
    assert flow.events == []
    assert flow.transitions == {"correct": None}


@pytest.mark.parametrize("flow_id", ["", "   "])
def test_flow_rejects_empty_id(flow_id):
    with pytest.raises(ValueError):
        SimulationFlow(flow_id, [])


def test_flow_rejects_non_list_events():
    with pytest.raises(TypeError):
        SimulationFlow("flow_a", {})


def test_flow_rejects_non_dict_evaluation():
    with pytest.raises(TypeError):
        SimulationFlow("flow_a", [], evaluation=[])


def test_flow_rejects_non_dict_transitions():
    with pytest.raises(TypeError):
        SimulationFlow("flow_a", [], transitions=[])


@pytest.mark.parametrize("transitions", [
    {"": "flow_b"},
    {"   ": "flow_b"},
    {1: "flow_b"},
])
def test_flow_rejects_invalid_transition_result(transitions):
    with pytest.raises(ValueError):
        SimulationFlow("flow_a", [], transitions=transitions)


@pytest.mark.parametrize("destination", ["", "   ", 1])
def test_flow_rejects_invalid_destination(destination):
    with pytest.raises(ValueError):
        SimulationFlow("flow_a", [], transitions={"correct": destination})
