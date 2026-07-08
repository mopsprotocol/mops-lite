import copy
import json

import pytest

from mops_lite import MOPSLiteClient


def _seed(client):
    return client.commit(
        {"value": 1},
        namespace="personal/query",
        key="local",
        schema_version="1.0",
        agent="agent:test",
        timestamp="2026-01-01T00:00:00.000Z",
        sanitize=False,
    )


def _context():
    return {
        "agent_id": "agent:test",
        "timestamp": "2026-01-01T00:00:01.000Z",
    }


def test_namespace_only_query_returns_semantic_state(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "query.jsonl"))
    _seed(client)

    result = client.query("personal/query")
    assert result == {"value": 1}

    with pytest.raises(TypeError):
        client.query("personal/query", "local")

    local = client.query_local("personal/query", "local")
    assert local is not None
    assert local["key"] == "local"
    assert local["payload"] == {"value": 1}


def test_execute_query_returns_raw_state_with_sibling_metadata(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "wire-query.jsonl"))
    receipt = _seed(client)

    response = client.execute(
        {
            "mop_version": "1.0",
            "namespace": "personal/query",
            "operation": "QUERY",
            "context": _context(),
        }
    )

    assert response == {
        "status": "OK",
        "state": {"value": 1},
        "metadata": {
            "schemaVersion": "1.0",
            "stateHash": receipt.state_hash,
            "commitId": receipt.commit_id,
            "timestamp": "2026-01-01T00:00:00.000Z",
        },
    }
    assert "results" not in response["state"]
    assert "key" not in response["metadata"]
    assert "payload" not in response["metadata"]


def test_query_rejects_conflicting_adapter_key_history(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "conflict.jsonl"))
    _seed(client)

    conflicting = copy.deepcopy(client.adapter.get_history("personal/query")[0])
    conflicting["key"] = "other"

    # Deliberately corrupt the backing file to exercise defensive read-time
    # detection. The public adapter append path now rejects this stale record.
    with open(client.adapter.path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(conflicting, ensure_ascii=False, allow_nan=False) + "\n")

    with pytest.raises(ValueError, match="conflicting adapter-local key bindings"):
        client.query("personal/query")
