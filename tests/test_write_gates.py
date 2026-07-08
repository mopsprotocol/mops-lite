import pytest

import mops_lite.client as client_module
from mops_lite import MOPSLiteClient
from mops_lite.reference_validator import ValidationError


def _client(tmp_path, name):
    return MOPSLiteClient(path=str(tmp_path / name))


def test_successful_write_records_all_four_gate_passes(tmp_path):
    client = _client(tmp_path, "success.jsonl")

    client.commit(
        {"status": "active"},
        namespace="personal/test",
        key="current",
        schema_version="1.0",
        agent="agent:test",
        timestamp="2026-01-01T00:00:00.000Z",
        sanitize=False,
    )

    envelope = client.history("personal/test", "current")[0]
    validation = envelope["adapterMeta"]["mopsValidation"]
    assert validation["result"] == "PASS"
    assert validation["gates"] == {
        "gate_1": "PASS",
        "gate_2": "PASS",
        "gate_3": "PASS",
        "gate_4": "PASS",
    }


def test_gate_1_rejection_is_not_appended(tmp_path):
    client = _client(tmp_path, "gate1.jsonl")

    with pytest.raises(ValidationError) as exc_info:
        client.commit(
            {"status": "active"},
            namespace="personal/test",
            key="current",
            operation="UPSERT",
            schema_version="1.0",
            agent="agent:test",
            timestamp="2026-01-01T00:00:00.000Z",
            sanitize=False,
        )

    assert exc_info.value.result.failed_gate == 1
    assert client.history("personal/test", "current") == []


def test_gate_2_rejection_is_not_appended(tmp_path, monkeypatch):
    client = _client(tmp_path, "gate2.jsonl")
    monkeypatch.setattr(
        client_module,
        "compute_state_hash",
        lambda state, fields: "sha256:" + "0" * 64,
    )

    with pytest.raises(ValidationError) as exc_info:
        client.commit(
            {"status": "active"},
            namespace="personal/test",
            key="current",
            schema_version="1.0",
            agent="agent:test",
            timestamp="2026-01-01T00:00:00.000Z",
            sanitize=False,
        )

    assert exc_info.value.result.failed_gate == 2
    assert client.history("personal/test", "current") == []


def test_gate_3_rejection_is_not_appended(tmp_path):
    client = _client(tmp_path, "gate3.jsonl")
    schema = {
        "$id": "inline/1.0",
        "version": "1.0",
        "fields": {
            "count": {"type": "integer", "required": True},
        },
    }

    with pytest.raises(ValidationError) as exc_info:
        client.commit(
            {"count": "not-an-integer"},
            namespace="personal/test",
            key="current",
            schema_version="1.0",
            schema_def=schema,
            agent="agent:test",
            timestamp="2026-01-01T00:00:00.000Z",
            sanitize=False,
        )

    assert exc_info.value.result.failed_gate == 3
    assert client.history("personal/test", "current") == []


def test_explicit_agent_rejection_is_not_appended(tmp_path):
    client = _client(tmp_path, "agent.jsonl")

    with pytest.raises(ValueError, match="Agent Identity"):
        client.commit(
            {"status": "active"},
            namespace="personal/test",
            key="current",
            schema_version="1.0",
            agent="",
            timestamp="2026-01-01T00:00:00.000Z",
            sanitize=False,
        )

    assert client.history("personal/test", "current") == []
