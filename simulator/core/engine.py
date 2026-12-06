
from datetime import datetime, timezone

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


def create_event(data):
    """Converte um acontecimento em um evento ECS.

    Campos obrigatórios: outcome, source_ip, user.
    Campos opcionais (padrão = comportamento SSH original): host, action,
    dataset, provider, category, type, message.
    """

    timestamp = datetime.now(timezone.utc).isoformat(
        timespec="milliseconds"
    ).replace("+00:00", "Z")

    action = data.get("action", DEFAULT_ACTION)

    message = data.get("message") or _default_message(
        action, data["outcome"], data["user"], data["source_ip"]
    )

    return {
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


def run_flow(
    flow,
    run_stop_event,
    flow_stop_event,
    lock,
    flow_started_event,
    flow_finished_event,
    event_sink=None
):
    """Executa os eventos de um fluxo com interrupção controlada."""

    print(f"Iniciando fluxo: {flow.id}")

    # A janela de avaliação só começa quando a Engine assume o fluxo.
    # O início e a conclusão de um fluxo vazio são sinalizados sob o lock.
    with lock:
        flow_started_event.set()
        if not flow.events:
            flow_finished_event.set()

    if not flow.events:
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

            event = create_event(occurrence)
            (event_sink if event_sink is not None else write_event)(event)

            # O último evento e a conclusão são registrados
            # dentro do mesmo bloqueio.
            if index == len(flow.events) - 1:
                flow_finished_event.set()

        print(
            f"[{event['@timestamp']}] "
            f"{occurrence['user']} - "
            f"{occurrence['outcome']}"
        )

    print(f"Fluxo finalizado: {flow.id}")

    return "completed"