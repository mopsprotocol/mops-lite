"""Known-limitation characterisation test for LocalJSONStore rollback.

This is NOT a conformance test and does not describe behaviour that MOPS
requires. It records a known boundary of the default reference storage
adapter: LocalJSONStore reads both history and the current Namespace head
from one JSONL file and keeps no independently protected checkpoint, so a
whole-store rollback (or truncation of the newest records) is not detected.

If an implementation change adds rollback detection, these tests should fail.
That is intended: update the README section "LocalJSONStore rollback-detection
boundary" and replace these tests with ones asserting the new detection.
"""

import shutil

from mops_lite import MOPSLiteClient

NAMESPACE = "personal/preferences/communication"
AGENT_ID = "agent:rollback-characterisation"
ORIGINAL = {"responseStyle": "concise", "includeTechnicalDetail": True}
UPDATED = {"responseStyle": "analytical", "includeTechnicalDetail": True}


def _ctx(timestamp):
    return {"agent_id": AGENT_ID, "timestamp": timestamp}


def _commit(client):
    response = client.execute(
        {
            "mop_version": "1.0",
            "namespace": NAMESPACE,
            "operation": "COMMIT",
            "context": _ctx("2026-01-01T00:00:00.000Z"),
            "schemaVersion": "1.0",
            "payload": dict(ORIGINAL),
        }
    )
    assert response["status"] == "OK", response


def _update(client):
    response = client.execute(
        {
            "mop_version": "1.0",
            "namespace": NAMESPACE,
            "operation": "UPDATE",
            "context": _ctx("2026-01-01T00:00:01.000Z"),
            "schemaVersion": "1.0",
            "payload": {"responseStyle": "analytical"},
        }
    )
    assert response["status"] == "OK", response
    assert response["state"] == UPDATED


def _query(client):
    return client.execute(
        {
            "mop_version": "1.0",
            "namespace": NAMESPACE,
            "operation": "QUERY",
            "context": _ctx("2026-01-01T00:00:02.000Z"),
        }
    )


def _history(client):
    return client.execute(
        {
            "mop_version": "1.0",
            "namespace": NAMESPACE,
            "operation": "HISTORY",
            "context": _ctx("2026-01-01T00:00:03.000Z"),
        }
    )


def _assert_rolled_back_silently(db):
    # A fresh client opened on the altered file sees no sign of the UPDATE.
    client = MOPSLiteClient(path=str(db))
    query = _query(client)
    history = _history(client)
    assert query["status"] == "OK", query
    assert query["state"] == ORIGINAL
    assert history["status"] == "OK", history
    assert len(history["history"]) == 1
    assert history["history"][0]["operation"] == "COMMIT"


def test_whole_store_restore_hides_later_transition(tmp_path):
    db = tmp_path / "store.jsonl"
    snapshot = tmp_path / "snapshot.jsonl"
    client = MOPSLiteClient(path=str(db))

    _commit(client)
    shutil.copy(db, snapshot)  # older, genuine copy of the whole store
    _update(client)
    shutil.copy(snapshot, db)  # whole-store rollback

    # The client that performed the UPDATE does not notice either.
    query = _query(client)
    assert query["status"] == "OK", query
    assert query["state"] == ORIGINAL
    _assert_rolled_back_silently(db)


def test_truncating_newest_record_hides_later_transition(tmp_path):
    db = tmp_path / "store.jsonl"
    client = MOPSLiteClient(path=str(db))

    _commit(client)
    _update(client)

    lines = db.read_text(encoding="utf-8").splitlines(keepends=True)
    assert len(lines) == 2
    db.write_text(lines[0], encoding="utf-8")  # drop the newest record only

    _assert_rolled_back_silently(db)
