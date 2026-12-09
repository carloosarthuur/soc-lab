from simulator.core.evaluator import Evaluator
from simulator.services.run_repository import load_runs, save_runs
from simulator.core.scenario import SimulationScenario
from simulator.core.flow_controller import FlowController
from simulator.core.engine import run_flow, event_timestamp

from functools import partial
from pathlib import Path
from simulator.services.event_writer import write_event
from threading import Event, Thread, Lock
from datetime import datetime, timezone
from uuid import uuid4
from time import monotonic


def current_timestamp():
    return datetime.now(timezone.utc).isoformat(
        timespec="seconds"
    ).replace("+00:00", "Z")


class RunManager:
    """Gerencia o ciclo de vida de uma run."""

    def __init__(self, instance_dir=None):
        self.evaluator = Evaluator()
        self.stop_event = None
        self.result_event = None
        self.thread = None
        self.lock = Lock()

        self.status = "idle"
        self.run_info = None
        self._load_runs = lambda: load_runs()
        self._save_runs = lambda runs: save_runs(runs)
        self._event_sink = None
        if instance_dir is not None:
            directory = Path(instance_dir).resolve()
            history = directory / "runs" / "history.json"
            events = directory / "events" / "simulated_events.jsonl"
            self._load_runs = partial(load_runs, path=history)
            self._save_runs = partial(save_runs, path=history)
            self._event_sink = partial(write_event, path=events)
        self.runs = self._load_runs()

        self.flow_controller = None
        self.flow_started_event = None
        self.flow_finished_event = None
        self._group_deadlines = {}
        self._flow_deadline = None

    def start(self, scenario: SimulationScenario):
        """Inicia uma nova execução."""

        with self.lock:
            if self.status == "running":
                raise RuntimeError("Já existe uma run em execução.")

            if self.thread and self.thread.is_alive():
                raise RuntimeError(
                    "A execução anterior ainda não terminou."
                )

            started_at = current_timestamp()
            run_started_at = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
            # Valida configurações antes de iniciar a Run ou gravar qualquer evento.
            group_durations = {}
            for flow in scenario.flows:
                if flow.timeout_group is not None:
                    duration = group_durations.setdefault(flow.timeout_group, flow.timeout_seconds)
                    if duration != flow.timeout_seconds:
                        raise ValueError(f"Durações diferentes no grupo {flow.timeout_group}.")
                for occurrence in flow.events:
                    if isinstance(occurrence, dict) and "timestamp_offset" in occurrence:
                        event_timestamp(occurrence, run_started_at)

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
            self._group_deadlines = {}
            self._flow_deadline = None

            self.run_info = {
                "run_id": self.flow_controller.run_id,
                "scenario_id": scenario.id,
                "status": "running",
                "started_at": started_at,
                "finished_at": None
            }

            self.runs[self.run_info["run_id"]] = self.run_info.copy()
            try:
                self._save_runs(self.runs)
            except Exception:
                self.runs.pop(self.run_info["run_id"], None)
                self.run_info["status"] = self.status = "error"
                self.run_info["finished_at"] = current_timestamp()
                raise

            self.thread = Thread(
                target=self._execute,
                daemon=True
            )

            try:
                self.thread.start()
            except Exception:
                self.run_info["status"] = self.status = "error"
                self.run_info["finished_at"] = current_timestamp()
                self.runs[self.run_info["run_id"]] = self.run_info.copy()
                self._save_runs(self.runs)
                raise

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

            if self._deadline_expired():
                return {"accepted": False, "reason": "flow_timeout"}

            if (
                self.flow_finished_event is None
                or self.flow_finished_event.is_set()
            ):
                return {
                    "accepted": False,
                    "reason": "flow_already_finished"
                }
            
            if self.flow_controller.pending_flow_id is not None:
                return {"accepted": False, "reason": "transition_pending"}

            flow = self.flow_controller.get_current_flow()

            result = self.evaluator.evaluate(flow, answer)

            if result == "manual":
                return {
                    "accepted": False,
                    "reason": "manual_evaluation_required"
                }

            if self._deadline_expired():
                return {"accepted": False, "reason": "flow_timeout"}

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

    def _deadline_expired(self):
        """Chamado sob o lock; o relógio monotônico é imune a ajustes de data/hora."""
        return self._flow_deadline is not None and monotonic() >= self._flow_deadline

    def _execute(self):
        """Coordena a execução dos fluxos da run."""

        try:
            run_started_at = datetime.fromisoformat(self.run_info["started_at"].replace("Z", "+00:00"))
            while True:
                with self.lock:
                    if self.stop_event.is_set():
                        self.status = "stopped"
                        break
                    flow = self.flow_controller.get_current_flow()
                    if flow is None:
                        self.status = "completed"
                        break
                    flow_stop_event = self.flow_controller.get_flow_stop_event()
                    flow_started_event = self.flow_started_event
                    flow_finished_event = self.flow_finished_event
                    if flow.timeout_group is None:
                        self._flow_deadline = None
                    else:
                        # Primeira entrada inicia o prazo. Reentradas nunca o renovam.
                        self._flow_deadline = self._group_deadlines.setdefault(
                            flow.timeout_group, monotonic() + flow.timeout_seconds)
                    deadline = self._flow_deadline

                args = (flow, self.stop_event, flow_stop_event, self.lock,
                        flow_started_event, flow_finished_event)
                kwargs = {}
                if self._event_sink is not None:
                    kwargs["event_sink"] = self._event_sink
                if any("timestamp_offset" in occurrence for occurrence in flow.events):
                    kwargs["run_started_at"] = run_started_at
                if deadline is not None:
                    kwargs["deadline"] = deadline
                execution_result = run_flow(*args, **kwargs)

                with self.lock:
                    if self.stop_event.is_set() or execution_result == "stopped":
                        self.status = "stopped"
                        break
                    if self.flow_controller.status == "completed":
                        self.status = "completed"
                        break

                    if self.flow_controller.pending_flow_id is None:
                        if execution_result != "completed":
                            raise RuntimeError("Fluxo interrompido sem transição.")
                        self.flow_controller.handle_result(
                            self.flow_controller.run_id,
                            self.flow_controller.current_flow_id,
                            "timeout"
                        )

                    self.result_event.clear()
                    if self.flow_controller.status == "completed":
                        self.status = "completed"
                        break
                    if self.flow_controller.advance() is None:
                        raise RuntimeError("Não foi possível avançar o fluxo.")
                    self.flow_started_event = Event()
                    self.flow_finished_event = Event()
                    self._flow_deadline = None

        except Exception as error:
            with self.lock:
                self.status = "error"
            print(f"Erro durante a execução: {error}")

        finally:
            with self.lock:
                self.run_info["status"] = self.status
                self.run_info["finished_at"] = current_timestamp()
                self.runs[self.run_info["run_id"]] = self.run_info.copy()
                try:
                    self._save_runs(self.runs)
                except Exception as error:
                    self.run_info["status"] = self.status = "error"
                    self.runs[self.run_info["run_id"]] = self.run_info.copy()
                    print(f"Erro ao salvar histórico: {error}")

    def stop(self):
        """Solicita a interrupção da run inteira."""

        with self.lock:
            if self.status != "running":
                print("Não existe uma run em execução.")
                return

            self.stop_event.set()
            self.flow_controller.get_flow_stop_event().set()
            self.result_event.set()

        print("Solicitação de interrupção enviada.")

    def wait(self):
        """Aguarda o término da execução."""

        with self.lock:
            thread = self.thread
        if thread and thread.ident is not None:
            thread.join()

    def get_status(self):
        with self.lock:
            return self.status

    def get_run_info(self):
        with self.lock:
            return self.run_info.copy() if self.run_info is not None else None


    def get_public_status(self):
        """Retorna um retrato consistente da janela de interação."""
        with self.lock:
            controller = self.flow_controller
            accepting = bool(
                self.status == "running"
                and controller is not None
                and controller.status == "running"
                and not self.stop_event.is_set()
                and self.flow_started_event.is_set()
                and not self.flow_finished_event.is_set()
                and not self._deadline_expired()
                and controller.pending_flow_id is None
            )
            return {
                "status": self.status,
                "run_id": self.run_info["run_id"] if self.run_info else None,
                "flow_id": controller.current_flow_id if accepting else None,
                "accepting_actions": accepting,
            }
