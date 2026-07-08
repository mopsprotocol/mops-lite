import pytest

from mops_lite.hashing import commit_id, compute_state_hash


def test_state_hash_excludes_agent_and_audit_metadata():
    state = {"status": "active"}
    base = {"namespace": "personal/test", "schemaVersion": "1.0"}

    expected = compute_state_hash(state, base)

    assert compute_state_hash(
        state,
        {
            **base,
            "agent": "agent-007",
            "timestamp": "2023-01-01T00:00:00.000Z",
            "provenance": {"source": "test"},
        },
    ) == expected


def test_state_hash_removes_only_top_level_extensions():
    base = {"namespace": "personal/test", "schemaVersion": "1.0"}

    assert compute_state_hash(
        {"status": "active", "extensions": {"debug": True}}, base
    ) == compute_state_hash({"status": "active"}, base)

    assert compute_state_hash(
        {"nested": {"extensions": {"debug": True}}}, base
    ) != compute_state_hash({"nested": {}}, base)


def test_state_hash_accepts_canonical_null_tombstone():
    value = compute_state_hash(
        None,
        {"namespace": "personal/test", "schemaVersion": "1.0"},
    )
    assert value.startswith("sha256:")
    assert len(value) == 71


def test_commit_id_covers_complete_commit_record_but_not_state():
    state = {"status": "active"}
    state_hash = compute_state_hash(
        state,
        {"namespace": "personal/test", "schemaVersion": "1.0"},
    )
    record = {
        "namespace": "personal/test",
        "schemaVersion": "1.0",
        "oldState": None,
        "newState": state_hash,
        "operation": "COMMIT",
        "agent": "agent-007",
        "timestamp": "2023-01-01T00:00:00.000Z",
    }

    first = commit_id(record)
    assert commit_id({**record, "provenance": {"source": "test"}}) != first
    assert compute_state_hash(
        state,
        {"namespace": "personal/test", "schemaVersion": "1.0"},
    ) == state_hash


def test_commit_id_rejects_recursive_commit_id_field():
    with pytest.raises(ValueError, match="must not be inside Commit Record"):
        commit_id({"commitId": "sha256:" + "0" * 64})
