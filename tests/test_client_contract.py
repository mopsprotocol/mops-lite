from mops_lite import MOPSLiteClient
from mops_lite.hashing import commit_id, compute_state_hash


def test_client_hashes_application_state_without_payload_wrapper(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "db.jsonl"))
    state = {"status": "active", "nested": {"score": 7}}
    scope = {"namespace": "personal/test", "schemaVersion": "1.0"}

    receipt = client.commit(
        state,
        namespace="personal/test",
        key="current",
        schema_version="1.0",
        agent="agent:test",
        timestamp="2026-01-01T00:00:00.000Z",
        sanitize=False,
    )

    assert receipt.state_hash == compute_state_hash(state, scope)
    assert receipt.state_hash != compute_state_hash({"payload": state}, scope)
    assert client.query("personal/test") == state


def test_storage_envelope_is_not_the_canonical_commit_record(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "db.jsonl"))
    state = {"status": "active"}

    receipt = client.commit(
        state,
        namespace="personal/test",
        key="current",
        schema_version="1.0",
        agent="agent:test",
        timestamp="2026-01-01T00:00:00.000Z",
        meta={"storageHint": "local"},
        sanitize=False,
    )

    envelope = client.history("personal/test")[0]
    record = envelope["commitRecord"]
    adapter_meta = envelope["adapterMeta"]

    assert set(record) == {
        "namespace",
        "schemaVersion",
        "oldState",
        "newState",
        "operation",
        "agent",
        "timestamp",
    }
    assert set(envelope) == {
        "key",
        "commitRecord",
        "state",
        "commitId",
        "adapterMeta",
    }
    assert envelope["key"] == "current"
    assert envelope["state"] == state
    assert adapter_meta["storageHint"] == "local"
    assert adapter_meta["schemaDef"]["version"] == "1.0"
    assert adapter_meta["mopsValidation"]["result"] == "PASS"
    assert adapter_meta["requestFingerprint"].startswith("sha256:")
    assert "key" not in record
    assert "state" not in record
    assert "commitId" not in record
    assert "adapterMeta" not in record
    assert "schemaDef" not in record
    assert "mopsValidation" not in record
    assert receipt.commit_id == commit_id(record) == envelope["commitId"]
