import pytest

from simulator.core.flow import SimulationFlow
from simulator.core.scenario import SimulationScenario


@pytest.fixture
def make_flow():
    def _make_flow(
        flow_id="flow_a",
        events=None,
        evaluation=None,
        transitions=None,
    ):
        return SimulationFlow(
            id=flow_id,
            events=[] if events is None else events,
            evaluation=(
                {"type": "automatic", "expected": "yes"}
                if evaluation is None else evaluation
            ),
            transitions={} if transitions is None else transitions,
        )
    return _make_flow


@pytest.fixture
def make_scenario():
    def _make_scenario(flows, initial_flow_id=None):
        return SimulationScenario(
            id="test_scenario",
            name="Cenário de teste",
            flows=flows,
            initial_flow_id=initial_flow_id or flows[0].id,
        )
    return _make_scenario
