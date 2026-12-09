from dataclasses import dataclass, field
from threading import TIMEOUT_MAX

from simulator.core.evaluator import validate_answer_routes


@dataclass
class SimulationFlow:
    """Representa um fluxo dentro de uma run."""

    id: str
    events: list[dict]
    evaluation: dict = field(default_factory=dict)
    transitions: dict[str, str | None] = field(default_factory=dict)
    timeout_group: str | None = None
    timeout_seconds: float | None = None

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

        # Sem grupo, preserva o timeout tradicional ao final dos eventos.
        if self.timeout_group is None and self.timeout_seconds is None:
            return
        if not isinstance(self.timeout_group, str) or not self.timeout_group.strip():
            raise ValueError("Informe timeout_group ao configurar um prazo compartilhado.")
        seconds = self.timeout_seconds
        if (isinstance(seconds, bool) or not isinstance(seconds, (int, float))
                or not 0 < seconds <= TIMEOUT_MAX):
            raise ValueError("timeout_seconds deve ser um número positivo e finito.")
