import pytest

import mops_lite.reference_validator as validator
from mops_lite import MOPSLiteClient
from mops_lite.cnf_jcs import canonicalize
from mops_lite.hashing import compute_state_hash
from mops_lite.reference_validator import (
    ValidationError,
    gate_3_schema_correctness,
    validate_candidate,
)


def test_cnf_uses_ecmascript_numbers_and_utf16_key_order():
    assert canonicalize(1e-7) == "1e-7"
    assert canonicalize(1e-6) == "0.000001"
    assert canonicalize(1e20) == "100000000000000000000"
    assert canonicalize(1e21) == "1e+21"
    assert canonicalize(-0.0) == "0"
    assert canonicalize({"\ue000": 1, "😀": 2}) == '{"😀":2,"\ue000":1}'


def test_cnf_preserves_mops_signed_int64_floor():
    assert canonicalize(-(2**63)) == str(-(2**63))
    assert canonicalize(2**63 - 1) == str(2**63 - 1)


def test_explicit_schema_version_is_immutable(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "schema.jsonl"))
    first_schema = {
        "$id": "inline/1.0",
        "version": "1.0",
        "fields": {"name": {"type": "string", "required": True}},
    }
    changed_schema = {
        "$id": "inline/1.0",
        "version": "1.0",
        "fields": {"count": {"type": "integer", "required": True}},
    }
    client.commit(
        {"name": "Ada"}, namespace="personal/schema", key="current",
        schema_version="1.0", schema_def=first_schema, agent="agent:test",
        timestamp="2026-01-01T00:00:00.000Z", sanitize=False,
    )

    with pytest.raises(ValueError, match="already bound"):
        client.commit(
            {"count": 1}, namespace="personal/schema", key="current",
            schema_version="1.0", schema_def=changed_schema, agent="agent:test",
            timestamp="2026-01-01T00:00:01.000Z", sanitize=False,
        )

    with pytest.raises(ValidationError) as exc_info:
        client.commit(
            {"count": 1}, namespace="personal/schema", key="current",
            schema_version="1.0", agent="agent:test",
            timestamp="2026-01-01T00:00:02.000Z", sanitize=False,
        )
    assert exc_info.value.result.failed_gate == 3
    assert len(client.history("personal/schema")) == 1


def test_auto_schema_update_remains_on_active_binding(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "auto.jsonl"))
    first = client.commit(
        {"count": 1}, namespace="personal/auto", key="current",
        agent="agent:test", timestamp="2026-01-01T00:00:00.000Z",
        sanitize=False,
    )
    with pytest.raises(ValidationError) as exc_info:
        client.commit(
            {"count": "many"}, namespace="personal/auto", key="current",
            operation="UPDATE", agent="agent:test",
            timestamp="2026-01-01T00:00:01.000Z", sanitize=False,
        )
    assert first.schema_version == "auto/personal/auto/current/v1"
    assert exc_info.value.result.failed_gate == 3
    assert len(client.history("personal/auto")) == 1


def test_extensions_are_isolated_from_schema_and_hash(tmp_path):
    schema = {
        "$id": "inline/1.0",
        "version": "1.0",
        "fields": {"status": {"type": "string", "required": True}},
    }
    client = MOPSLiteClient(path=str(tmp_path / "extensions.jsonl"))
    receipt = client.commit(
        {"status": "ok", "extensions": {"vendor": {"debug": True}}},
        namespace="personal/extensions", key="current", schema_version="1.0",
        schema_def=schema, agent="agent:test",
        timestamp="2026-01-01T00:00:00.000Z", sanitize=False,
    )
    assert receipt.state_hash == compute_state_hash(
        {"status": "ok"},
        {"namespace": "personal/extensions", "schemaVersion": "1.0"},
    )

    with pytest.raises(ValidationError) as exc_info:
        client.commit(
            {"status": "changed", "extensions": "invalid"},
            namespace="personal/extensions", key="current", operation="UPDATE",
            schema_version="1.0", agent="agent:test",
            timestamp="2026-01-01T00:00:01.000Z", sanitize=False,
        )
    assert exc_info.value.result.failed_gate == 3
    assert "G3.9" in exc_info.value.result.message


def test_constraints_are_enforced_and_unknown_rules_fail_closed():
    record = {"schemaVersion": "1.0"}
    state = {"age": 17, "code": "abc"}
    schema = {
        "$id": "inline/1.0",
        "version": "1.0",
        "fields": {
            "age": {"type": "integer", "constraints": [{"rule": "min", "value": 18}]},
            "code": {"type": "string", "constraints": [{"rule": "regex", "value": "[A-Z]+"}]},
        },
    }
    ok, message = gate_3_schema_correctness(record, state, schema)
    assert not ok and message.startswith("G3.3")

    schema["fields"]["age"]["constraints"] = [{"rule": "custom_runtime_check"}]
    ok, message = gate_3_schema_correctness(record, {"age": 18, "code": "ABC"}, schema)
    assert not ok and "Unsupported constraint rule" in message


def test_validate_candidate_does_not_invoke_later_gates(monkeypatch):
    calls = []
    record = {
        "namespace": "personal/test", "schemaVersion": "1.0",
        "oldState": None, "newState": "sha256:" + "0" * 64,
        "operation": "INVALID", "agent": "agent:test",
        "timestamp": "2026-01-01T00:00:00.000Z",
    }

    def later(*args, **kwargs):
        calls.append("later")
        return True, "PASS"

    monkeypatch.setattr(validator, "gate_2_cryptographic_verification", later)
    monkeypatch.setattr(validator, "gate_3_schema_correctness", later)
    monkeypatch.setattr(validator, "gate_4_operational_safety", later)
    result = validate_candidate(record, {}, {"$id": "inline/1.0", "version": "1.0", "fields": {}})
    assert result.failed_gate == 1
    assert calls == []
