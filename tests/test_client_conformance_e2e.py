import json
from dataclasses import asdict

from mops_lite import MOPSLiteClient
from mops_lite.hashing import commit_id, compute_state_hash
from mops_lite.reference_validator import validate_candidate

GATES = {"gate_1", "gate_2", "gate_3", "gate_4"}
RECORD_FIELDS = {
    "namespace", "schemaVersion", "oldState", "newState",
    "operation", "agent", "timestamp",
}
OPTIONAL_FIELDS = {"policyContext", "provenance"}


def emit(client, *, namespace, key, prior=None, **kwargs):
    receipt = client.commit(namespace=namespace, key=key, **kwargs)
    envelope = client.history(namespace, key)[-1]
    record = envelope["commitRecord"]
    state = envelope["state"]
    schema = envelope["adapterMeta"]["schemaDef"]
    result = validate_candidate(
        record, state, schema, prior, state_is_prepared=True
    )

    assert result.ok and result.failed_gate is None
    assert set(result.gate_results) == GATES
    assert all(message.startswith("PASS") for message in result.gate_results.values())
    assert envelope["adapterMeta"]["mopsValidation"] == {
        "gates": result.gate_results,
        "result": "PASS",
    }
    assert RECORD_FIELDS <= set(record) <= RECORD_FIELDS | OPTIONAL_FIELDS
    assert not ({"key", "state", "commitId", "adapterMeta"} & set(record))
    assert record["newState"] == compute_state_hash(state, record)
    assert envelope["commitId"] == commit_id(record) == receipt.commit_id
    assert receipt.state_hash == record["newState"]
    assert record["oldState"] == (None if prior is None else prior["newState"])

    diagnostic_projection = {
        "namespace": record["namespace"],
        "schemaVersion": record["schemaVersion"],
        "stateHash": record["newState"],
        "payload": state,
        "commitId": envelope["commitId"],
        "timestamp": record["timestamp"],
    }
    assert client.query(namespace) == state
    assert client.query_local(namespace, key) == {
        **diagnostic_projection,
        "key": key,
    }
    return {"receipt": asdict(receipt), "envelope": envelope}


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def test_frozen_real_client_genesis_vector(tmp_path):
    path = tmp_path / "genesis.jsonl"
    vector = emit(
        MOPSLiteClient(path=str(path)),
        payload={"displayName": "Åsa", "active": True, "visits": 1},
        namespace="personal/profile",
        key="current",
        schema_version="1.0",
        agent="agent:alpha",
        timestamp="2026-01-01T00:00:00.000Z",
        sanitize=False,
    )
    assert vector["receipt"]["state_hash"] == (
        "sha256:107c225141a563925fc6bca9d25cce2c30cdec5baf94f6a99875481ff5acc91d"
    )
    assert vector["receipt"]["commit_id"] == (
        "sha256:2bc55e69155da3ad82498b3f642c29cf6e74bfd39c2bd00e2215beef148fbeb5"
    )
    assert read_jsonl(path) == [vector["envelope"]]


def test_real_client_chain_update_and_redaction(tmp_path):
    path = tmp_path / "chain.jsonl"
    client = MOPSLiteClient(path=str(path))
    first = emit(
        client,
        payload={"status": "active", "revision": 1},
        namespace="personal/document", key="primary",
        schema_version="1.0", agent="agent:writer",
        timestamp="2026-01-01T00:00:00.000Z", sanitize=False,
    )
    second = emit(
        client,
        payload={"status": "active", "revision": 2},
        namespace="personal/document", key="primary",
        prior=first["envelope"]["commitRecord"], operation="UPDATE",
        schema_version="1.0", agent="agent:writer",
        timestamp="2026-01-01T00:00:01.000Z", sanitize=False,
    )
    third = emit(
        client,
        payload=None,
        namespace="personal/document", key="primary",
        prior=second["envelope"]["commitRecord"], operation="REDACT",
        schema_version="1.0", agent="user:owner",
        policy_context={"reason": "erasure", "policyRef": "POL-001"},
        timestamp="2026-01-01T00:00:02.000Z", sanitize=False,
    )
    assert third["envelope"]["state"] is None
    assert read_jsonl(path) == [
        first["envelope"], second["envelope"], third["envelope"]
    ]


def test_real_client_hash_scope_relations(tmp_path):
    common = dict(
        payload={"status": "stable"}, namespace="personal/firewall",
        key="current", schema_version="1.0", agent="agent:one",
        timestamp="2026-01-01T00:00:00.000Z", sanitize=False,
    )
    a = emit(
        MOPSLiteClient(path=str(tmp_path / "a.jsonl")),
        provenance={"model": "a", "confidence": 0.9}, **common,
    )
    b = emit(
        MOPSLiteClient(path=str(tmp_path / "b.jsonl")),
        provenance={"model": "b", "confidence": 0.1}, **common,
    )
    c = emit(
        MOPSLiteClient(path=str(tmp_path / "c.jsonl")),
        **{**common, "agent": "agent:two"},
    )
    assert a["receipt"]["state_hash"] == b["receipt"]["state_hash"]
    assert a["receipt"]["state_hash"] == c["receipt"]["state_hash"]
    assert a["receipt"]["commit_id"] != b["receipt"]["commit_id"]
    assert a["receipt"]["commit_id"] != c["receipt"]["commit_id"]

    base = dict(
        namespace="personal/extensions", key="current",
        schema_version="1.0", agent="agent:one",
        timestamp="2026-01-01T00:00:00.000Z", sanitize=False,
    )
    plain = emit(
        MOPSLiteClient(path=str(tmp_path / "plain.jsonl")),
        payload={"status": "stable"}, **base,
    )
    extended = emit(
        MOPSLiteClient(path=str(tmp_path / "extended.jsonl")),
        payload={"status": "stable", "extensions": {"debug": True}}, **base,
    )
    assert plain["receipt"]["state_hash"] == extended["receipt"]["state_hash"]
    assert plain["receipt"]["commit_id"] == extended["receipt"]["commit_id"]


def test_real_client_coerces_before_hashing(tmp_path):
    version = "auto/personal/coercion/current/v1"
    schema = {
        "$id": version,
        "version": version,
        "fields": {
            "enabled": {"type": "boolean", "required": True},
            "count": {"type": "integer", "required": True},
        },
    }
    raw = {"enabled": "true", "count": "7"}
    prepared = {"enabled": True, "count": 7}
    vector = emit(
        MOPSLiteClient(path=str(tmp_path / "coercion.jsonl")),
        payload=raw, namespace="personal/coercion", key="current",
        schema_version=version, schema_def=schema, agent="agent:coercer",
        timestamp="2026-01-01T00:00:00.000Z", sanitize=False,
    )
    record = vector["envelope"]["commitRecord"]
    assert vector["envelope"]["state"] == prepared
    assert record["newState"] == compute_state_hash(prepared, record)
    assert record["newState"] != compute_state_hash(raw, record)


def test_real_client_exercises_jcs_key_and_number_edges(tmp_path):
    vector = emit(
        MOPSLiteClient(path=str(tmp_path / "jcs-edge.jsonl")),
        payload={"\ue000": "bmp", "😀": "supplementary", "small": 1e-7},
        namespace="conformance/cnf", key="edge", schema_version="1.0",
        agent="agent:jcs", timestamp="2026-01-01T00:00:00.000Z",
        sanitize=False,
    )
    assert vector["receipt"]["state_hash"] == (
        "sha256:68a8fdcdc1c810683e3ce5b69ed354f0351f45c332af60a286e1316fdd625643"
    )
    assert vector["receipt"]["commit_id"] == (
        "sha256:5d34dcbe5b78bfdde4f9868cc43576023a4246574da8e2d7207794360d883c3f"
    )


def test_identical_requests_replay_byte_identically(tmp_path):
    request = dict(
        payload={"name": "café", "count": 3}, namespace="personal/replay",
        key="current", schema_version="1.0", agent="agent:replay",
        timestamp="2026-01-01T00:00:00.000Z", sanitize=False,
    )
    path_a, path_b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    a = emit(MOPSLiteClient(path=str(path_a)), **request)
    b = emit(MOPSLiteClient(path=str(path_b)), **request)
    assert a == b
    assert path_a.read_bytes() == path_b.read_bytes()
