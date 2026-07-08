from mops_lite import MOPSLiteClient
from mops_lite.hashing import request_fingerprint


def _context(second):
    return {
        "agent_id": "agent:test",
        "timestamp": f"2026-01-01T00:00:{second:02d}.000Z",
    }


def test_request_fingerprint_deduplicates_retry(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "retry.jsonl"))
    request = {
        "mop_version": "1.0",
        "namespace": "personal/retry",
        "operation": "COMMIT",
        "context": _context(0),
        "schemaVersion": "1.0",
        "payload": {"value": 1},
    }

    first = client.execute(request)
    second = client.execute(request)

    assert first == second
    history = client.history("personal/retry")
    assert len(history) == 1
    meta = history[0]["adapterMeta"]
    assert meta["requestFingerprint"] == request_fingerprint(request)
    assert meta["expectedPriorHead"] is None


def test_fingerprint_uses_exact_admitted_update_request(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "exact.jsonl"))
    assert client.execute(
        {
            "mop_version": "1.0",
            "namespace": "personal/exact",
            "operation": "COMMIT",
            "context": _context(0),
            "schemaVersion": "1.0",
            "payload": {"a": 1, "b": 2},
        }
    )["status"] == "OK"

    update = {
        "mop_version": "1.0",
        "namespace": "personal/exact",
        "operation": "UPDATE",
        "context": _context(1),
        "payload": {"a": 3},
    }
    assert client.execute(update)["status"] == "OK"

    meta = client.history("personal/exact")[-1]["adapterMeta"]
    assert meta["requestFingerprint"] == request_fingerprint(update)


def test_same_fingerprint_is_not_reused_after_head_changes(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "head.jsonl"))
    first_request = {
        "mop_version": "1.0",
        "namespace": "personal/head",
        "operation": "COMMIT",
        "context": _context(0),
        "schemaVersion": "1.0",
        "payload": {"value": 1},
    }
    intervening_request = {
        **first_request,
        "context": _context(1),
    }

    first = client.execute(first_request)
    assert first["status"] == "OK"
    assert client.execute(intervening_request)["status"] == "OK"
    replay = client.execute(first_request)

    history = client.history("personal/head")
    assert replay["status"] == "OK"
    assert len(history) == 3
    assert replay["metadata"]["commitId"] != first["metadata"]["commitId"]
    assert history[-1]["adapterMeta"]["expectedPriorHead"] == history[-2]["commitRecord"]["newState"]
