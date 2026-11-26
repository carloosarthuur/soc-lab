
from threading import Event


class FlowController:
    """Controla os fluxos pertencentes a uma única run."""

    def __init__(self, run_id, flows, initial_flow_id):
        if not run_id.strip():
            raise ValueError("A run precisa ter um identificador.")

        if not flows:
            raise ValueError("A run precisa ter pelo menos um fluxo.")

        self.run_id = run_id
        self.flows = {}

        for flow in flows:
            if flow.id in self.flows:
                raise ValueError(f"Fluxo duplicado: {flow.id}")

            self.flows[flow.id] = flow

        if initial_flow_id not in self.flows:
            raise ValueError("Fluxo inicial não encontrado.")

        for flow in self.flows.values():
            for destination in flow.transitions.values():
                if destination is not None and destination not in self.flows:
                    raise ValueError(
                        f"Destino de transição inexistente: {destination}"
                    )

        self.current_flow_id = initial_flow_id
        self.status = "running"

        # Sinal exclusivo para interromper o fluxo atual.
        self.flow_stop_event = Event()

        # Guarda o próximo fluxo até a interrupção ser concluída.
        self.pending_flow_id = None

    def get_current_flow(self):
        if self.status != "running":
            return None

        return self.flows[self.current_flow_id]

    def get_flow_stop_event(self):
        return self.flow_stop_event

    def handle_result(self, run_id, flow_id, result):
        if self.status != "running":
            return {"accepted": False, "reason": "run_not_running"}

        if run_id != self.run_id:
            return {"accepted": False, "reason": "run_mismatch"}

        if flow_id != self.current_flow_id:
            return {"accepted": False, "reason": "flow_mismatch"}

        if self.pending_flow_id is not None:
            return {"accepted": False, "reason": "transition_pending"}

        if not isinstance(result, str) or not result.strip():
            raise ValueError("Resultado da avaliação inválido.")

        if result == "incorrect":
            return {"accepted": True, "action": "stay"}

        if result == "complete":
            self.status = "completed"
            self.flow_stop_event.set()
            return {"accepted": True, "action": "run_completed"}

        flow = self.get_current_flow()

        if result == "timeout" and result not in flow.transitions:
            self.status = "completed"
            self.flow_stop_event.set()

            return {
                "accepted": True,
                "action": "run_completed",
                "reason": "timeout_no_transition"
            }

        if result not in flow.transitions:
            return {
                "accepted": True,
                "action": "stay",
                "reason": "no_transition"
            }

        destination = flow.transitions[result]

        if destination is None:
            self.status = "completed"
            self.flow_stop_event.set()
            return {"accepted": True, "action": "run_completed"}

        # Solicita a interrupção do fluxo atual.
        self.pending_flow_id = destination
        self.flow_stop_event.set()

        return {
            "accepted": True,
            "action": "transition_requested",
            "next_flow_id": destination
        }

    def advance(self):
        """Ativa o próximo fluxo após a interrupção do atual."""

        if self.status != "running":
            return None

        if self.pending_flow_id is None:
            return None

        self.current_flow_id = self.pending_flow_id
        self.pending_flow_id = None

        # Cria um novo sinal para o próximo fluxo.
        self.flow_stop_event = Event()

        return self.get_current_flow()
