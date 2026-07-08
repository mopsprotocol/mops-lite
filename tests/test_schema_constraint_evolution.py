import pytest

from mops_lite import MOPSLiteClient
from mops_lite.reference_validator import ValidationError


def _schema(version):
    return {
        "$id": version,
        "version": version,
        "fields": {
            "score": {
                "type": "integer",
                "required": True,
                "constraints": [{"rule": "min", "value": 0}],
            }
        },
    }


def _client(tmp_path):
    version = "auto/personal/constrained/current/v1"
    client = MOPSLiteClient(path=str(tmp_path / "constrained.jsonl"))
    client.commit(
        {"score": 1},
        namespace="personal/constrained",
        key="current",
        schema_version=version,
        schema_def=_schema(version),
        agent="agent:test",
        timestamp="2026-01-01T00:00:00.000Z",
        sanitize=False,
    )
    return client


def test_implicit_auto_schema_evolution_preserves_existing_constraints(tmp_path):
    client = _client(tmp_path)
    with pytest.raises(ValidationError) as exc_info:
        client.commit(
            {"score": -1},
            namespace="personal/constrained",
            key="current",
            operation="UPDATE",
            agent="agent:test",
            timestamp="2026-01-01T00:00:01.000Z",
            sanitize=False,
        )

    assert exc_info.value.result.failed_gate == 3
    assert "Minimum violated" in exc_info.value.result.message
    assert len(client.history("personal/constrained", "current")) == 1


def test_constrained_auto_schema_structural_change_requires_explicit_version(tmp_path):
    client = _client(tmp_path)
    with pytest.raises(ValueError, match="explicit new schemaVersion"):
        client.commit(
            {"score": 2, "label": "new"},
            namespace="personal/constrained",
            key="current",
            operation="UPDATE",
            agent="agent:test",
            timestamp="2026-01-01T00:00:02.000Z",
            sanitize=False,
        )

    assert len(client.history("personal/constrained", "current")) == 1
