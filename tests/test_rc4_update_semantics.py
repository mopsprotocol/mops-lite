from mops_lite import MOPSLiteClient


def _context(second):
    return {
        "agent_id": "agent:test",
        "timestamp": f"2026-01-01T00:00:{second:02d}.000Z",
    }


def test_update_is_partial_and_uses_active_schema(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "update.jsonl"))
    first = {
        "mop_version": "1.0",
        "namespace": "personal/update",
        "operation": "COMMIT",
        "context": _context(0),
        "schemaVersion": "1.0",
        "payload": {"a": 1, "b": 2},
    }
    second = {
        "mop_version": "1.0",
        "namespace": "personal/update",
        "operation": "UPDATE",
        "context": _context(1),
        "payload": {"a": 3},
    }
    assert client.execute(first)["status"] == "OK"
    assert client.execute(second)["status"] == "OK"
    assert client.query("personal/update") == {"a": 3, "b": 2}
