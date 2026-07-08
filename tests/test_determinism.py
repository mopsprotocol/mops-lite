import pytest

from mops_lite import MOPSLiteClient


def test_state_hash_deterministic_for_same_state_and_schema(tmp_path):
    payload = {"a": 1, "b": "x"}
    first = MOPSLiteClient(path=str(tmp_path / "a.jsonl")).commit(
        payload,
        namespace="auto/test",
        key="k1",
        schema_version="1.0",
        agent="agent:test",
        timestamp="2026-01-01T00:00:00Z",
    )
    second = MOPSLiteClient(path=str(tmp_path / "b.jsonl")).commit(
        payload,
        namespace="auto/test",
        key="k2",
        schema_version="1.0",
        agent="agent:test",
        timestamp="2026-01-01T00:00:01Z",
    )
    assert first.state_hash == second.state_hash


def test_commit_id_changes_with_timestamp(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "db2.jsonl"))
    payload = {"a": 1}
    first = client.commit(
        payload,
        namespace="auto/test",
        key="k1",
        agent="agent:test",
        timestamp="2026-01-01T00:00:00Z",
    )
    second = client.commit(
        payload,
        namespace="auto/test",
        key="k1",
        agent="agent:test",
        timestamp="2026-01-01T00:00:01Z",
    )
    assert first.commit_id != second.commit_id


def test_timestamp_extra_precision_is_rejected(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "db3.jsonl"))
    with pytest.raises(ValueError):
        client.commit(
            {"x": 1},
            namespace="auto/test",
            key="k",
            agent="agent:test",
            timestamp="2026-01-01T00:00:00.123456Z",
        )


def test_chain_continuity_oldstate_equals_prior_newstate(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "db4.jsonl"))
    client.commit(
        {"x": 1},
        namespace="auto/test",
        key="k",
        agent="agent:test",
        timestamp="2026-01-01T00:00:00Z",
    )
    client.commit(
        {"x": 2},
        namespace="auto/test",
        key="k",
        agent="agent:test",
        timestamp="2026-01-01T00:00:01Z",
    )
    history = client.history("auto/test")
    first = history[0]["commitRecord"]
    second = history[1]["commitRecord"]
    assert second["oldState"] == first["newState"]
