
from datetime import datetime, timedelta, timezone
from math import isfinite
from time import monotonic

from simulator.core.event_fields import add_event_fields
from simulator.services.event_writer import write_event


DEFAULT_HOST = "linux-server-01"
DEFAULT_ACTION = "ssh_login"
DEFAULT_DATASET = "soc.authentication"
DEFAULT_PROVIDER = "sshd"
DEFAULT_CATEGORY = ["authentication"]
DEFAULT_TYPE = ["start"]


def _as_list(value):
    """ECS espera listas em event.category e event.type."""

    if isinstance(value, str):
        return [value]

    return list(value)


def _default_message(action, outcome, user, source_ip):
    if action == DEFAULT_ACTION:
        return f"SSH login {outcome} for user {user} from {source_ip}"

    return f"{action} {outcome} for user {user} from {source_ip}"


def event_timestamp(data, run_started_at=None):
    """Resolve o horário do evento; offsets são relativos ao início da Run."""
    if "timestamp_offset" not in data:
        instant = datetime.now(timezone.utc)
    else:
        offset = data["timestamp_offset"]
        if (isinstance(offset, bool) or not isinstance(offset, (int, float))
                or (isinstance(offset, float) and not isfinite(offset)) or offset > 0):
            raise ValueError("timestamp_offset deve ser um número finito não positivo, em segundos.")
        if not isinstance(run_started_at, datetime) or run_started_at.utcoffset() is None:
            raise ValueError("timestamp_offset exige o horário de início da Run com fuso horário.")
        try:
            instant = run_started_at.astimezone(timezone.utc) + timedelta(seconds=offset)
        except (ValueError, OverflowError) as error:
            raise ValueError("timestamp_offset fora do intervalo de datas suportado.") from error
    return instant.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def create_event(data, *, run_started_at=None):
    """Converte um acontecimento em um evento ECS.

    Campos obrigatórios: outcome, source_ip, user.
    Campos opcionais (padrão = comportamento SSH original): host, action,
    dataset, provider, category, type, message, timestamp_offset, fields.
    """

    timestamp = event_timestamp(data, run_started_at)

    action = data.get("action", DEFAULT_ACTION)

    message = data.get("message") or _default_message(
        action, data["outcome"], data["user"], data["source_ip"]
    )

    event = {
        "@timestamp": timestamp,
        "ecs": {
            "version": "8.17.0"
        },
        "event": {
            "kind": "event",
            "category": _as_list(data.get("category", DEFAULT_CATEGORY)),
            "type": _as_list(data.get("type", DEFAULT_TYPE)),
            "action": action,
            "outcome": data["outcome"],
            "dataset": data.get("dataset", DEFAULT_DATASET),
            "provider": data.get("provider", DEFAULT_PROVIDER)
        },
        "source": {
            "ip": data["source_ip"]
        },
        "user": {
            "name": data["user"]
        },
        "host": {
            "name": data.get("host", DEFAULT_HOST)
        },
        "message": message
    }
    return add_event_fields(event, data.get("fields", {}))


def run_flow(
    flow,
    run_stop_event,
    flow_stop_event,
    lock,
    flow_started_event,
    flow_finished_event,
    event_sink=None,
    *,
    run_started_at=None,
    deadline=None
):
    """Executa os eventos de um fluxo com interrupção controlada."""

    print(f"Iniciando fluxo: {flow.id}")

    # A janela de avaliação só começa quando a Engine assume o fluxo.
    # O início e a conclusão de um fluxo vazio são sinalizados sob o lock.
    with lock:
        flow_started_event.set()
        if not flow.events and deadline is None:
            flow_finished_event.set()

    if not flow.events and deadline is None:
        print(f"Fluxo finalizado: {flow.id}")
        return "completed"

    for index, occurrence in enumerate(flow.events):

        if run_stop_event.is_set():
            print("Run interrompida.")
            return "stopped"

        if flow_stop_event.is_set():
            print("Fluxo interrompido por transição.")
            return "interrupted"

        delay = occurrence["delay"]
        if deadline is not None:
            delay = min(delay, max(0, deadline - monotonic()))

        if flow_stop_event.wait(delay):
            if run_stop_event.is_set():
                print("Run interrompida.")
                return "stopped"

            print("Fluxo interrompido por transição.")
            return "interrupted"

        with lock:

            if run_stop_event.is_set():
                print("Run interrompida.")
                return "stopped"

            if flow_stop_event.is_set():
                print("Fluxo interrompido por transição.")
                return "interrupted"

            # Um evento atrasado não pode ser emitido depois do prazo.
            if deadline is not None and monotonic() >= deadline:
                flow_finished_event.set()
                print(f"Prazo encerrado: {flow.id}")
                return "completed"

            if "timestamp_offset" in occurrence:
                event = create_event(occurrence, run_started_at=run_started_at)
            else:
                event = create_event(occurrence)
            (event_sink if event_sink is not None else write_event)(event)

            # O último evento e a conclusão são registrados
            # dentro do mesmo bloqueio.
            if index == len(flow.events) - 1 and deadline is None:
                flow_finished_event.set()

        print(
            f"[{event['@timestamp']}] "
            f"{occurrence['user']} - "
            f"{occurrence['outcome']}"
        )

    # Grupos têm prazo explícito: terminar os eventos não fecha a janela.
    if deadline is not None:
        flow_stop_event.wait(max(0, deadline - monotonic()))
        with lock:
            if run_stop_event.is_set():
                return "stopped"
            if flow_stop_event.is_set():
                return "interrupted"
            flow_finished_event.set()
        print(f"Prazo encerrado: {flow.id}")

    print(f"Fluxo finalizado: {flow.id}")

    return "completed"