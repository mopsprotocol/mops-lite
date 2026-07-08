import pytest

from mops_lite import MOPSLiteClient


def test_update_requires_prior_record(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "update.jsonl"))

    with pytest.raises(ValueError, match="requires an existing Memory Object"):
        client.commit(
            {"status": "active"},
            namespace="personal/test",
            key="current",
            operation="UPDATE",
            schema_version="1.0",
            agent="agent:test",
            timestamp="2026-01-01T00:00:00.000Z",
            sanitize=False,
        )

    assert client.history("personal/test") == []
