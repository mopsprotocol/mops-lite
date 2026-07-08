import pytest

from mops_lite import MOPSLiteClient
from mops_lite.autoschema import infer_schema_def
from mops_lite.reference_validator import (
    ValidationError,
    gate_3_schema_correctness,
    prepare_state_for_validation,
)
from mops_lite.timestamps import normalize_timestamp


def _auto_schema(fields):
    version = "auto/personal/coercion/current/v1"
    return version, {"$id": version, "version": version, "fields": fields}


def test_closed_coercion_table_accepts_only_normative_literals(tmp_path):
    version, schema = _auto_schema(
        {
            "enabled": {"type": "boolean", "required": True},
            "count": {"type": "integer", "required": True},
            "half": {"type": "number", "required": True},
            "nothing": {"type": "null", "required": True},
            "at": {"type": "timestamp", "required": True},
        }
    )
    raw = {
        "enabled": "true",
        "count": "7",
        "half": "0.5",
        "nothing": "null",
        "at": "2026-01-01T00:00:00Z",
    }
    assert prepare_state_for_validation(raw, schema) == {
        "enabled": True,
        "count": 7,
        "half": 0.5,
        "nothing": None,
        "at": "2026-01-01T00:00:00.000Z",
    }

    for prohibited in ("yes", "1", "on", "True"):
        path = tmp_path / f"prohibited-{prohibited}.jsonl"
        client = MOPSLiteClient(path=str(path))
        with pytest.raises(ValidationError) as exc_info:
            client.commit(
                {**raw, "enabled": prohibited},
                namespace="personal/coercion",
                key="current",
                schema_version=version,
                schema_def=schema,
                agent="agent:test",
                timestamp="2026-01-01T00:00:00Z",
                sanitize=False,
            )
        assert exc_info.value.result.failed_gate == 3
        assert client.history("personal/coercion", "current") == []


def test_numeric_coercion_is_lossless_and_bounded():
    version, schema = _auto_schema(
        {
            "integer": {"type": "integer"},
            "number": {"type": "number"},
        }
    )
    assert prepare_state_for_validation(
        {"integer": "-42", "number": "0.5"}, schema
    ) == {"integer": -42, "number": 0.5}
    assert prepare_state_for_validation(
        {"integer": str(2**63), "number": "0.1"}, schema
    ) == {"integer": str(2**63), "number": "0.1"}


def test_schema_grammar_is_validated_even_for_tombstones():
    record = {"schemaVersion": "1.0"}
    malformed = [
        {"$id": "", "version": "1.0", "fields": {}},
        {"$id": "inline/1.0", "version": "bad", "fields": {}},
        {"$id": "inline/1.0", "version": "1.0", "fields": []},
        {
            "$id": "inline/1.0",
            "version": "1.0",
            "fields": {"x": {"type": "string", "required": "yes"}},
        },
        {
            "$id": "inline/1.0",
            "version": "1.0",
            "fields": {"x": {"type": "unknown-type"}},
        },
        {
            "$id": "inline/1.0",
            "version": "1.0",
            "fields": {"x": {"type": "integer", "default": "wrong"}},
        },
    ]
    for schema in malformed:
        ok, message = gate_3_schema_correctness(record, None, schema)
        assert not ok
        assert message.startswith("G3.1")


def test_auto_schema_identity_cannot_be_spoofed(tmp_path):
    schema = {
        "$id": "auto/personal/spoof/current/v1",
        "version": "1.0",
        "fields": {},
    }
    client = MOPSLiteClient(path=str(tmp_path / "spoof.jsonl"))
    with pytest.raises(ValidationError) as exc_info:
        client.commit(
            {"undeclared": "value"},
            namespace="personal/spoof",
            key="current",
            schema_version="1.0",
            schema_def=schema,
            agent="agent:test",
            timestamp="2026-01-01T00:00:00Z",
            sanitize=False,
        )
    assert exc_info.value.result.failed_gate == 3
    assert "Auto SchemaDef.$id" in exc_info.value.result.message


@pytest.mark.parametrize(
    ("field", "value"),
    [("policy_context", "not-an-object"), ("provenance", ["not", "object"])],
)
def test_optional_commit_record_fields_must_be_objects(tmp_path, field, value):
    client = MOPSLiteClient(path=str(tmp_path / f"{field}.jsonl"))
    kwargs = {field: value}
    with pytest.raises(ValidationError) as exc_info:
        client.commit(
            {"status": "ok"},
            namespace="personal/record-shape",
            key="current",
            schema_version="1.0",
            agent="agent:test",
            timestamp="2026-01-01T00:00:00Z",
            sanitize=False,
            **kwargs,
        )
    assert exc_info.value.result.failed_gate == 1
    assert client.history("personal/record-shape", "current") == []


def test_normative_schema_inference_reads_beyond_preview_sample(tmp_path):
    payload = {"items": [1] * 16 + ["seventeenth"]}
    version = "auto/personal/arrays/current/v1"
    schema = infer_schema_def(payload, schema_id=version, version=version)
    assert {item["type"] for item in schema["fields"]["items"]["items"]} == {
        "integer",
        "string",
    }

    client = MOPSLiteClient(path=str(tmp_path / "array.jsonl"))
    receipt = client.commit(
        payload,
        namespace="personal/arrays",
        key="current",
        agent="agent:test",
        timestamp="2026-01-01T00:00:00Z",
        sanitize=False,
    )
    assert receipt.schema_version == version


def test_timestamp_normalisation_validates_the_instant(tmp_path):
    assert normalize_timestamp("2026-01-01T00:00:00Z") == (
        "2026-01-01T00:00:00.000Z"
    )
    assert normalize_timestamp("2026-01-01T00:00:00.1Z") == (
        "2026-01-01T00:00:00.100Z"
    )
    assert normalize_timestamp("2026-01-01T00:00:00.12Z") == (
        "2026-01-01T00:00:00.120Z"
    )

    invalid = [
        "2026-02-30T00:00:00Z",
        "2026-01-01T24:00:00Z",
        "2026-01-01T00:00:60Z",
        "2026-01-01T00:00:00.fooZ",
        "2026-01-01T00:00:00.0000Z",
        "2026-01-01T00:00:00+10:00",
        "2026-01-01T00:00:00.000+10:00",
    ]
    for index, timestamp in enumerate(invalid):
        client = MOPSLiteClient(path=str(tmp_path / f"invalid-{index}.jsonl"))
        with pytest.raises(ValueError):
            client.commit(
                {"status": "ok"},
                namespace="personal/time",
                key="current",
                schema_version="1.0",
                agent="agent:test",
                timestamp=timestamp,
                sanitize=False,
            )


def test_local_json_rejects_non_finite_adapter_metadata(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "strict.jsonl"))
    with pytest.raises(ValueError, match="Out of range float values"):
        client.commit(
            {"status": "ok"},
            namespace="personal/strict-json",
            key="current",
            schema_version="1.0",
            agent="agent:test",
            timestamp="2026-01-01T00:00:00Z",
            meta={"score": float("nan")},
            sanitize=False,
        )
    assert client.history("personal/strict-json", "current") == []


def test_receipt_uses_schema_version_with_compatibility_alias(tmp_path):
    receipt = MOPSLiteClient(path=str(tmp_path / "receipt.jsonl")).commit(
        {"status": "ok"},
        namespace="personal/receipt",
        key="current",
        schema_version="1.0",
        agent="agent:test",
        timestamp="2026-01-01T00:00:00Z",
        sanitize=False,
    )
    assert receipt.schema_version == "1.0"
    assert receipt.schema_id == receipt.schema_version
