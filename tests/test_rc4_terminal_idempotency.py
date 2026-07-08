import copy

import pytest

from mops_lite import MOPSLiteClient
from mops_lite.hashing import request_fingerprint


def _context(second):
    return {
        "agent_id": "agent:test",
        "timestamp": f"2026-01-01T00:00:{second:02d}.000Z",
    }


@pytest.mark.parametrize("operation", ["DELETE", "REDACT"])
def test_terminal_state_rejects_new_destructive_transition(tmp_path, operation):
    client = MOPSLiteClient(path=str(tmp_path / f"{operation.lower()}-terminal.jsonl"))
    namespace = f"personal/{operation.lower()}-terminal"
    commit_request = {
        "mop_version": "1.0",
        "namespace": namespace,
        "operation": "COMMIT",
        "context": _context(0),
        "schemaVersion": "1.0",
        "payload": {"value": 1},
    }
    destructive_request = {
        "mop_version": "1.0",
        "namespace": namespace,
        "operation": operation,
        "context": _context(1),
        "policyContext": {"reason": "test"},
    }

    assert client.execute(commit_request)["status"] == "OK"
    first = client.execute(destructive_request)

    assert first["status"] == "OK"
    assert first["state"] is None
    assert client.execute(copy.deepcopy(destructive_request)) == first
    assert len(client.history(namespace)) == 2

    changed_request = copy.deepcopy(destructive_request)
    changed_request["context"] = _context(2)
    rejected = client.execute(changed_request)

    assert rejected["status"] == "CONFLICT"
    assert rejected["error"]["class"] == "StateConflictError"
    assert "terminal State" in rejected["error"]["message"]
    assert len(client.history(namespace)) == 2


def test_matching_fingerprint_with_rebound_prior_head_is_revalidated(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "rebound-prior-head.jsonl"))
    request = {
        "mop_version": "1.0",
        "namespace": "personal/rebound-prior-head",
        "operation": "COMMIT",
        "context": _context(0),
        "schemaVersion": "1.0",
        "payload": {"value": 1},
    }

    first = client.execute(request)
    first_head = client.history(request["namespace"])[-1]
    rebound_head = first_head["commitRecord"]["newState"]

    receipt = client.commit(
        request["payload"],
        namespace=request["namespace"],
        operation=request["operation"],
        schema_version=request["schemaVersion"],
        agent=request["context"]["agent_id"],
        timestamp=request["context"]["timestamp"],
        sanitize=False,
        _request_fingerprint=request_fingerprint(request),
        _expected_prior_head=rebound_head,
    )

    history = client.history(request["namespace"])
    assert len(history) == 2
    assert receipt.commit_id != first["metadata"]["commitId"]
    assert history[-1]["adapterMeta"]["expectedPriorHead"] == rebound_head
