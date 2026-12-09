import json
from datetime import datetime, timezone
from threading import Event, Lock

import pytest

from simulator.core.engine import create_event, run_flow
from simulator.core.event_fields import FIELD_TYPES


def occurrence(**kwargs):
    return {"delay": 0, "user": "tester", "source_ip": "10.50.10.11",
            "outcome": "success", **kwargs}


def test_optional_network_fields_keep_base_fields():
    event = create_event(occurrence(fields={"source.port": 50123,
        "destination.ip": "10.50.20.40", "destination.port": 445,
        "network.bytes": 2048, "source.bytes": 1500,
        "destination.bytes": 548, "network.transport": "tcp"}))
    assert event["source"] == {"ip": "10.50.10.11", "port": 50123, "bytes": 1500}
    assert event["destination"] == {"ip": "10.50.20.40", "port": 445, "bytes": 548}
    assert event["network"] == {"bytes": 2048, "transport": "tcp"}
    assert event["event"]["action"] == "ssh_login"


def test_all_supported_fields_are_nested_and_json_serializable():
    examples = {"text": "example", "ip": "2001:db8::1", "ip_list": ["10.50.10.11"],
                "text_list": ["a@example.com"], "port": 443, "long": 2048, "status": 200}
    fields = {name: examples[kind] for name, kind in FIELD_TYPES.items()}
    event = json.loads(json.dumps(create_event(occurrence(fields=fields))))
    for name, value in fields.items():
        current = event
        for part in name.split("."):
            current = current[part]
        assert current == value
    assert event["soc"]["session"]["id"] == "example"


def test_historical_event_preserves_offset_and_fields():
    event = create_event(occurrence(timestamp_offset=-1200, fields={"file.name": "report.txt"}),
                         run_started_at=datetime(2027, 1, 1, 12, tzinfo=timezone.utc))
    assert event["@timestamp"] == "2027-01-01T11:40:00.000Z"
    assert event["file"]["name"] == "report.txt"


def test_event_lists_are_not_shared_or_mutated():
    data = occurrence(fields={"email.to.address": ["a@example.com"]})
    event = create_event(data)
    event["email"]["to"]["address"].append("b@example.com")
    assert data["fields"]["email.to.address"] == ["a@example.com"]
    assert create_event(data)["email"]["to"]["address"] == ["a@example.com"]


@pytest.mark.parametrize("name,value", [
    ("@timestamp", "2027-01-01"), ("source.ip", "10.50.10.99"),
    ("event.outcome", "failure"), ("unknown.field", "x"),
    ("destination.ip", "invalid"), ("destination.port", 65536),
    ("network.bytes", True), ("network.bytes", -1),
    ("file.size", 2**63), ("http.response.status_code", 99),
    ("email.to.address", "a@example.com"), ("host.ip", ["invalid"]),
    ("process.name", ""),
])
def test_rejects_invalid_fields(name, value):
    with pytest.raises(ValueError):
        create_event(occurrence(fields={name: value}))


def test_rejects_non_dict_fields():
    with pytest.raises(TypeError):
        create_event(occurrence(fields=[]))


def test_run_flow_writes_optional_fields(make_flow):
    written = []
    result = run_flow(make_flow(events=[occurrence(fields={"soc.session.id": "sess-01"})]),
                      Event(), Event(), Lock(), Event(), Event(), event_sink=written.append)
    assert result == "completed"
    assert written[0]["soc"]["session"]["id"] == "sess-01"
