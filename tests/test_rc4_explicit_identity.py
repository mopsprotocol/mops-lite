import pytest

from mops_lite import MOPSLiteClient


def test_explicit_inputs_and_single_key_binding(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "identity.jsonl"))
    with pytest.raises(ValueError):
        client.commit(
            {"value": 1}, namespace="personal/identity", key="primary",
            schema_version="1.0", timestamp="2026-01-01T00:00:00.000Z",
            sanitize=False,
        )
    client.commit(
        {"value": 1}, namespace="personal/identity", key="primary",
        schema_version="1.0", agent="agent:test",
        timestamp="2026-01-01T00:00:00.000Z", sanitize=False,
    )
    with pytest.raises(ValueError):
        client.commit(
            {"value": 2}, namespace="personal/identity", key="secondary",
            schema_version="1.0", agent="agent:test",
            timestamp="2026-01-01T00:00:01.000Z", sanitize=False,
        )
