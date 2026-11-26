from simulator.core.evaluator import Evaluator
from simulator.services.run_repository import load_runs, save_runs
from simulator.core.scenario import SimulationScenario
from simulator.core.flow_controller import FlowController
from simulator.core.engine import run_flow

from threading import Event, Thread, Lock
from datetime import datetime, timezone
from uuid import uuid4


def current_timestamp():
    return datetime.now(timezone.utc).isoformat(
        timespec="seconds"
    ).replace("+00:00", "Z")


class RunManager:
    """Gerencia o ciclo de vida de uma run."""

    def __init__(self):
        self.evaluator = Evaluator()
        self.stop_event = None
        self.result_event = None
        self.thread = None
        self.lock = Lock()

        self.status = "idle"
        self.run_info = None
        self.runs = load_runs()

        self.flow_controller = None
        self.flow_started_event = None
        self.flow_finished_event = None

    def start(self, scenario: SimulationScenario):
        """Inicia uma nova execução."""

        if self.status == "running":
            raise RuntimeError("Já existe uma run em execução.")

        if self.thread and self.thread.is_alive():
            raise RuntimeError(
                "A execução anterior ainda não terminou."
            )

        self.flow_controller = FlowController(
            run_id=f"run-{uuid4().hex[:8]}",
            flows=scenario.flows,
            initial_flow_id=scenario.initial_flow_id
        )

        self.stop_event = Event()
        self.result_event = Event()
        self.flow_started_event = Event()
        self.flow_finished_event = Event()
        self.status = "running"

        self.run_info = {
            "run_id": self.flow_controller.run_id,
            "scenario_id": scenario.id,
            "status": "running",
            "started_at": current_timestamp(),
            "finished_at": None
        }

        self.runs[self.run_info["run_id"]] = self.run_info.copy()
        save_runs(self.runs)

        self.thread = Thread(
            target=self._execute,
            daemon=True
        )

        self.thread.start()

        print(f"Run iniciada: {self.run_info['run_id']}")

    def submit_result(self, run_id, flow_id, answer):
        """Recebe e avalia a resposta do participante."""

        with self.lock:

            if (
                self.status != "running"
                or self.stop_event is None
                or self.stop_event.is_set()
            ):
                return {
                    "accepted": False,
                    "reason": "run_not_running"
                }

            if self.flow_controller.status != "running":
                return {
                    "accepted": False,
                    "reason": "run_not_running"
                }

            if run_id != self.flow_controller.run_id:
                return {
                    "accepted": False,
                    "reason": "run_mismatch"
                }

            if flow_id != self.flow_controller.current_flow_id:
                return {
                    "accepted": False,
                    "reason": "flow_mismatch"
                }
            if (
                self.flow_started_event is None
                or not self.flow_started_event.is_set()
            ):
                return {
                    "accepted": False,
                    "reason": "flow_not_started"
                }

            if (
                self.flow_finished_event is None
                or self.flow_finished_event.is_set()
            ):
                return {
                    "accepted": False,
                    "reason": "flow_already_finished"
                }
            
            flow = self.flow_controller.get_current_flow()

            result = self.evaluator.evaluate(flow, answer)

            if result == "manual":
                return {
                    "accepted": False,
                    "reason": "manual_evaluation_required"
                }

            response = self.flow_controller.handle_result(
                run_id,
                flow_id,
                result
            )

            if response["accepted"] and response["action"] in (
                "transition_requested",
                "run_completed"
            ):
                self.result_event.set()

            return response

    def _execute(self):
        """Coordena a execução dos fluxos da run."""

        try:
            while not self.stop_event.is_set():

                with self.lock:
                    flow = self.flow_controller.get_current_flow()
                    flow_stop_event = (
                        self.flow_controller.get_flow_stop_event()
                    )
                    flow_started_event = self.flow_started_event
                    flow_finished_event = self.flow_finished_event

                if flow is None:
                    self.status = "completed"
                    break

                execution_result = run_flow(
                    flow,
                    self.stop_event,
                    flow_stop_event,
                    self.lock,
                    flow_started_event,
                    flow_finished_event
                )

                if self.stop_event.is_set():
                    self.status = "stopped"
                    break

                with self.lock:

                    if self.flow_controller.status == "completed":
                        self.status = "completed"
                        break

                    if execution_result == "interrupted":
                        self.result_event.clear()
                        next_flow = self.flow_controller.advance()
                        if next_flow is not None:
                            # Prepara o sinal do próximo fluxo enquanto
                            # ainda mantemos o lock da transição.
                            self.flow_started_event = Event()
                            self.flow_finished_event = Event()
                        continue

                    if execution_result == "stopped":
                        self.status = "stopped"
                        break

                # Os eventos terminaram.
                # Se não houve transição, considera timeout.
                with self.lock:

                    if self.flow_controller.status == "completed":
                        self.status = "completed"
                        break

                    if self.flow_controller.pending_flow_id is not None:
                        next_flow = self.flow_controller.advance()
                        if next_flow is not None:
                            self.flow_started_event = Event()
                            self.flow_finished_event = Event()
                        self.result_event.clear()
                        continue

                    current_flow_id = self.flow_controller.current_flow_id

                    response = self.flow_controller.handle_result(
                        self.flow_controller.run_id,
                        current_flow_id,
                        "timeout"
                    )

                    self.result_event.clear()

                    if response["action"] == "run_completed":
                        self.status = "completed"
                        break

                    if response["action"] == "transition_requested":
                        next_flow = self.flow_controller.advance()
                        if next_flow is not None:
                            self.flow_started_event = Event()
                            self.flow_finished_event = Event()
                        continue

        except Exception as error:
            self.status = "error"
            print(f"Erro durante a execução: {error}")

        finally:
            self.run_info["status"] = self.status
            self.run_info["finished_at"] = current_timestamp()

            self.runs[self.run_info["run_id"]] = self.run_info.copy()
            save_runs(self.runs)

    def stop(self):
        """Solicita a interrupção da run inteira."""

        if self.status != "running":
            print("Não existe uma run em execução.")
            return

        self.stop_event.set()

        with self.lock:
            self.flow_controller.get_flow_stop_event().set()

        self.result_event.set()

        print("Solicitação de interrupção enviada.")

    def wait(self):
        """Aguarda o término da execução."""

        if self.thread:
            self.thread.join()

    def get_status(self):
        return self.status

    def get_run_info(self):
        return self.run_info