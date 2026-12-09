"""Optional ECS fields shared by attack events and future noise generators."""

from ipaddress import ip_address

# Explicit allowlist: a scenario cannot overwrite the timestamp or base fields.
# The soc.* namespace is reserved for local extensions, not official ECS fields.
FIELD_TYPES = {
    "source.port": "port",
    "source.bytes": "long",
    "destination.ip": "ip",
    "destination.port": "port",
    "destination.bytes": "long",
    "host.ip": "ip_list",
    "user.email": "text",
    "event.id": "text",
    "event.code": "text",
    "process.name": "text",
    "process.executable": "text",
    "process.pid": "long",
    "process.command_line": "text",
    "file.name": "text",
    "file.path": "text",
    "file.extension": "text",
    "file.size": "long",
    "email.message_id": "text",
    "email.subject": "text",
    "email.from.address": "text_list",
    "email.to.address": "text_list",
    "network.bytes": "long",
    "network.transport": "text",
    "network.protocol": "text",
    "network.direction": "text",
    "url.path": "text",
    "url.domain": "text",
    "http.request.method": "text",
    "http.response.status_code": "status",
    "soc.session.id": "text",
    "soc.repository.name": "text",
}


def _valid_ip(value):
    if not isinstance(value, str) or "%" in value:
        return False
    try:
        ip_address(value)
    except ValueError:
        return False
    return True


def _valid_text(value):
    return isinstance(value, str) and bool(value.strip())


def _validated_value(name, value, kind):
    if kind == "ip":
        valid = _valid_ip(value)
    elif kind == "text":
        valid = _valid_text(value)
    elif kind in {"text_list", "ip_list"}:
        predicate = _valid_ip if kind == "ip_list" else _valid_text
        valid = isinstance(value, (list, tuple)) and bool(value) and all(
            predicate(item) for item in value
        )
        if valid:
            return list(value)
    else:
        limits = {"long": (0, 2**63 - 1), "port": (0, 65535), "status": (100, 599)}
        lower, upper = limits[kind]
        valid = type(value) is int and lower <= value <= upper
    if not valid:
        raise ValueError(f"Valor inválido para {name}: esperado {kind}.")
    return value


def add_event_fields(event, fields):
    """Merge validated dotted fields into a freshly created nested event."""
    if not isinstance(fields, dict):
        raise TypeError("fields deve ser um dicionário de campos opcionais.")
    validated = []
    for name, value in fields.items():
        if not isinstance(name, str) or name not in FIELD_TYPES:
            raise ValueError(f"Campo opcional não suportado: {name!r}.")
        validated.append((name, _validated_value(name, value, FIELD_TYPES[name])))
    for name, value in validated:
        parts = name.split(".")
        current = event
        for part in parts[:-1]:
            current = current.setdefault(part, {})
        current[parts[-1]] = value
    return event
