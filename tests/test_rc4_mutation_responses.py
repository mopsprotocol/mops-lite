import copy

import pytest

from mops_lite import MOPSLiteClient


def _context(second):
    return {
        "agent_id": "agent:test",
        "timestamp": f"2026-01-01T00:00:{second:02d}.000Z",
    }


def _assert_metadata_matches_head(client, namespace, response):
    envelope = client.adapter.get_history(namespace)[-1]
    record = envelope["commitRecord"]
    assert response["metadata"] == {
        "commitId": envelope["commitId"],
        "stateHash": record["newState"],
        "schemaVersion": record["schemaVersion"],
        "timestamp": record["timestamp"],
    }


def test_execute_commit_returns_persisted_state_with_sibling_metadata(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "commit-response.jsonl"))
    request = {
        "mop_version": "1.0",
        "namespace": "personal/commit-response",
        "operation": "COMMIT",
        "context": _context(0),
        "schemaVersion": "1.0",
        "payload": {"a": 1, "b": 2},
    }

    response = client.execute(request)

    assert response["status"] == "OK"
    assert response["state"] == {"a": 1, "b": 2}
    assert not {"commitId", "stateHash", "schemaVersion"} & set(response["state"])
    _assert_metadata_matches_head(client, request["namespace"], response)

    assert client.execute(copy.deepcopy(request)) == response


def test_execute_update_returns_complete_projected_state(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "update-response.jsonl"))
    namespace = "personal/update-response"
    assert client.execute(
        {
            "mop_version": "1.0",
            "namespace": namespace,
            "operation": "COMMIT",
            "context": _context(0),
            "schemaVersion": "1.0",
            "payload": {"a": 1, "b": 2},
        }
    )["status"] == "OK"

    response = client.execute(
        {
            "mop_version": "1.0",
            "namespace": namespace,
            "operation": "UPDATE",
            "context": _context(1),
            "payload": {"a": 3},
        }
    )

    assert response["status"] == "OK"
    assert response["state"] == {"a": 3, "b": 2}
    assert response["state"] == client.query(namespace)
    _assert_metadata_matches_head(client, namespace, response)


@pytest.mark.parametrize("operation", ["DELETE", "REDACT"])
def test_execute_destructive_mutation_returns_null_state(tmp_path, operation):
    client = MOPSLiteClient(path=str(tmp_path / f"{operation.lower()}-response.jsonl"))
    namespace = f"personal/{operation.lower()}-response"
    assert client.execute(
        {
            "mop_version": "1.0",
            "namespace": namespace,
            "operation": "COMMIT",
            "context": _context(0),
            "schemaVersion": "1.0",
            "payload": {"value": 1},
        }
    )["status"] == "OK"

    response = client.execute(
        {
            "mop_version": "1.0",
            "namespace": namespace,
            "operation": operation,
            "context": _context(1),
            "policyContext": {"reason": "test"},
        }
    )

    assert response["status"] == "OK"
    assert response["state"] is None
    assert client.query(namespace) is None
    _assert_metadata_matches_head(client, namespace, response)
