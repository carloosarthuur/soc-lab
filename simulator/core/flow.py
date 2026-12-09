from dataclasses import dataclass, field

from simulator.core.evaluator import validate_answer_routes


@dataclass
class SimulationFlow:
    """Representa um fluxo dentro de uma run."""

    id: str
    events: list[dict]
    evaluation: dict = field(default_factory=dict)
    transitions: dict[str, str | None] = field(default_factory=dict)

    def __post_init__(self):
        if not self.id.strip():
            raise ValueError("O fluxo precisa ter um identificador.")

        if not isinstance(self.events, list):
            raise TypeError("events precisa ser uma lista.")

        if not isinstance(self.evaluation, dict):
            raise TypeError("evaluation precisa ser um dicionário.")

        if not isinstance(self.transitions, dict):
            raise TypeError("transitions precisa ser um dicionário.")

        for result, destination in self.transitions.items():
            if not isinstance(result, str) or not result.strip():
                raise ValueError("Resultado de transição inválido.")

            if destination is not None:
                if not isinstance(destination, str) or not destination.strip():
                    raise ValueError("Destino de transição inválido.")

        validate_answer_routes(self.evaluation, self.transitions)
