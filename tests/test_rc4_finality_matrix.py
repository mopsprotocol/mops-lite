import copy

import pytest

from mops_lite import MOPSLiteClient


def _context(second):
    return {
        "agent_id": "agent:test",
        "timestamp": f"2026-01-01T00:00:{second:02d}.000Z",
    }


def _request(namespace, operation, second):
    request = {
        "mop_version": "1.0",
        "namespace": namespace,
        "operation": operation,
        "context": _context(second),
    }
    if operation == "COMMIT":
        request["schemaVersion"] = "1.0"
        request["payload"] = {"value": 2}
    elif operation == "UPDATE":
        request["payload"] = {"value": 2}
    else:
        request["policyContext"] = {"reason": "finality test"}
    return request


@pytest.mark.parametrize("first_operation", ["DELETE", "REDACT"])
@pytest.mark.parametrize("next_operation", ["COMMIT", "UPDATE", "DELETE", "REDACT"])
def test_final_state_rejects_new_changes(tmp_path, first_operation, next_operation):
    namespace = f"personal/{first_operation.lower()}-{next_operation.lower()}-final"
    client = MOPSLiteClient(path=str(tmp_path / f"{namespace.replace('/', '-')}.jsonl"))
    initial = {
        "mop_version": "1.0",
        "namespace": namespace,
        "operation": "COMMIT",
        "context": _context(0),
        "schemaVersion": "1.0",
        "payload": {"value": 1},
    }
    first_request = _request(namespace, first_operation, 1)

    assert client.execute(initial)["status"] == "OK"
    first_result = client.execute(first_request)
    assert first_result["status"] == "OK"
    assert first_result["state"] is None

    assert client.execute(copy.deepcopy(first_request)) == first_result
    assert len(client.history(namespace)) == 2

    result = client.execute(_request(namespace, next_operation, 2))
    assert result["status"] == "CONFLICT"
    assert result["error"]["class"] == "StateConflictError"
    assert "terminal State" in result["error"]["message"]
    assert len(client.history(namespace)) == 2
