from dataclasses import dataclass
from simulator.core.flow import SimulationFlow


@dataclass
class SimulationScenario:
    """Representa a definição de um cenário de simulação."""

    id: str
    name: str
    flows: list[SimulationFlow]
    initial_flow_id: str