"""Retrieval-time StateHash verification (F-018; rc4 §§3.5.2, 3.6.7, 3.6.9).

Both bundled adapters verify every persisted envelope of a Namespace against
its stored StateHash whenever that Namespace is retrieved, including inside
the compare-and-append critical section. Failures are reported at the
canonical boundary as ERROR / ExecutionError, nothing is appended, and stored
records are never repaired or rewritten.

Out of scope here (see F-016, F-017, F-019): whole-store rollback, valid-prefix
truncation, fabricated internally consistent records, record authenticity,
freshness, client mutation preconditions and revision identity.
"""

import json

import pytest

from mops_lite import MOPSLiteClient
from mops_lite.stores import InMemoryStore, StorageIntegrityError

NS = "personal/preferences/communication"
OTHER_NS = "personal/preferences/other"


def _ts(second):
    return f"2026-01-01T00:00:{second:02d}.000Z"


def _commit(client, namespace=NS, payload=None, second=0):
    return client.execute({
        "mop_version": "1.0", "namespace": namespace, "operation": "COMMIT",
        "context": {"agent_id": "agent:owner", "timestamp": _ts(second)},
        "schemaVersion": "1.0", "payload": payload or {"style": "concise"},
    })


def _update(client, namespace=NS, payload=None, second=1):
    return client.execute({
        "mop_version": "1.0", "namespace": namespace, "operation": "UPDATE",
        "context": {"agent_id": "agent:owner", "timestamp": _ts(second)},
        "payload": payload or {"style": "analytical"},
    })


def _destroy(client, operation, second=2):
    return client.execute({
        "mop_version": "1.0", "namespace": NS, "operation": operation,
        "context": {"agent_id": "agent:owner", "timestamp": _ts(second)},
        "policyContext": {"reason": "user request"},
    })


def _query(client, namespace=NS):
    return client.execute({
        "mop_version": "1.0", "namespace": namespace, "operation": "QUERY",
        "context": {"agent_id": "agent:reader", "timestamp": _ts(50)},
    })


def _history(client, namespace=NS):
    return client.execute({
        "mop_version": "1.0", "namespace": namespace, "operation": "HISTORY",
        "context": {"agent_id": "agent:reader", "timestamp": _ts(51)},
    })


# --- adapter harness: the same scenarios run against both bundled adapters ---

class _JsonHarness:
    name = "local_json"

    def __init__(self, tmp_path):
        self.path = tmp_path / "store.jsonl"
        self.client = MOPSLiteClient(path=str(self.path))

    def records(self):
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def write(self, records):
        self.path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")

    def fresh_client(self):
        return MOPSLiteClient(path=str(self.path))


class _MemoryHarness:
    name = "in_memory"

    def __init__(self, tmp_path):
        self.store = InMemoryStore()
        self.client = MOPSLiteClient(adapter=self.store)

    def records(self):
        return json.loads(json.dumps(self.store._records))

    def write(self, records):
        self.store._records[:] = json.loads(json.dumps(records))

    def fresh_client(self):
        return MOPSLiteClient(adapter=self.store)


@pytest.fixture(params=[_JsonHarness, _MemoryHarness], ids=lambda h: h.name)
def harness(request, tmp_path):
    return request.param(tmp_path)


def _seed(harness):
    assert _commit(harness.client)["status"] == "OK"
    assert _update(harness.client)["status"] == "OK"


def _tamper(harness, index, mutate):
    records = harness.records()
    mutate(records[index])
    harness.write(records)


def _assert_integrity_error(response):
    assert response["status"] == "ERROR", response
    assert response["error"]["class"] == "ExecutionError", response
    assert "StateHash verification failed" in response["error"]["message"], response
    assert "state" not in response and "history" not in response


# --- acceptance criteria ---

def test_valid_state_is_served_unchanged(harness):
    _seed(harness)
    query = _query(harness.fresh_client())
    assert query["status"] == "OK"
    assert query["state"] == {"style": "analytical"}
    history = _history(harness.fresh_client())
    assert history["status"] == "OK" and len(history["history"]) == 2


def test_modified_current_state_is_rejected(harness):
    _seed(harness)
    _tamper(harness, -1, lambda e: e.__setitem__("state", {"style": "TAMPERED"}))
    _assert_integrity_error(_query(harness.fresh_client()))


def test_modified_historical_state_fails_query_history_and_mutation(harness):
    _seed(harness)
    _tamper(harness, 0, lambda e: e.__setitem__("state", {"style": "TAMPERED"}))
    before = harness.records()
    client = harness.fresh_client()
    _assert_integrity_error(_query(client))
    _assert_integrity_error(_history(client))
    _assert_integrity_error(_update(client, payload={"style": "brief"}, second=9))
    assert harness.records() == before  # nothing appended, nothing rewritten


def test_mismatched_stored_statehash_is_rejected(harness):
    _seed(harness)
    _tamper(harness, -1, lambda e: e["commitRecord"].__setitem__("newState", "sha256:" + "0" * 64))
    _assert_integrity_error(_query(harness.fresh_client()))


def test_mutation_on_corrupted_head_appends_nothing(harness):
    _seed(harness)
    _tamper(harness, -1, lambda e: e.__setitem__("state", {"style": "TAMPERED"}))
    before = harness.records()
    _assert_integrity_error(_update(harness.fresh_client(), payload={"style": "brief"}, second=9))
    assert harness.records() == before


def test_corruption_is_not_repaired_or_rewritten(harness):
    _seed(harness)
    _tamper(harness, -1, lambda e: e.__setitem__("state", {"style": "TAMPERED"}))
    before = harness.records()
    client = harness.fresh_client()
    _query(client)
    _history(client)
    assert harness.records() == before


@pytest.mark.parametrize("operation", ["DELETE", "REDACT"])
def test_valid_tombstone_verifies(harness, operation):
    _seed(harness)
    assert _destroy(harness.client, operation)["status"] == "OK"
    query = _query(harness.fresh_client())
    assert query["status"] == "OK" and query["state"] is None
    assert _history(harness.fresh_client())["status"] == "OK"


def test_missing_namespace_keeps_namespace_error(harness):
    _seed(harness)
    query = _query(harness.fresh_client(), namespace="personal/does/not/exist")
    assert query["status"] == "INVALID"
    assert query["error"]["class"] == "NamespaceError"


def test_corruption_does_not_block_unrelated_namespace(harness):
    _seed(harness)
    assert _commit(harness.client, namespace=OTHER_NS, payload={"style": "other"}, second=5)["status"] == "OK"
    records = harness.records()
    target = next(i for i, r in enumerate(records) if r["commitRecord"]["namespace"] == NS)
    _tamper(harness, target, lambda e: e.__setitem__("state", {"style": "TAMPERED"}))
    client = harness.fresh_client()
    _assert_integrity_error(_query(client, namespace=NS))
    other = _query(client, namespace=OTHER_NS)
    assert other["status"] == "OK" and other["state"] == {"style": "other"}
    assert _update(client, namespace=OTHER_NS, payload={"style": "other2"}, second=6)["status"] == "OK"


def test_exact_retry_behaviour_is_preserved(harness):
    first = _commit(harness.client)
    retry = _commit(harness.client)
    assert first["status"] == retry["status"] == "OK"
    assert retry["metadata"]["commitId"] == first["metadata"]["commitId"]
    assert len(harness.records()) == 1


def test_top_level_extensions_remain_outside_hashscope(harness):
    """StateHash excludes top-level ``extensions``; so does verification.

    An edit there is not detected. This records the HashScope boundary; it is
    not a claim that arbitrary changes are detected.
    """
    assert _commit(harness.client, payload={"style": "concise", "extensions": {"note": "a"}})["status"] == "OK"
    _tamper(harness, -1, lambda e: e["state"].__setitem__("extensions", {"note": "EDITED"}))
    query = _query(harness.fresh_client())
    assert query["status"] == "OK"
    assert query["state"]["extensions"] == {"note": "EDITED"}


def test_adapter_raises_integrity_error_directly(harness):
    _seed(harness)
    _tamper(harness, -1, lambda e: e.__setitem__("state", {"style": "TAMPERED"}))
    adapter = harness.fresh_client().adapter
    with pytest.raises(StorageIntegrityError):
        adapter.get_head(NS)
    with pytest.raises(StorageIntegrityError):
        adapter.get_history(NS)


@pytest.mark.parametrize(
    "commit_record",
    [
        {},                                     # missing Namespace
        {"namespace": 7},                       # non-string Namespace
        {"namespace": ""},                      # empty Namespace
        {"namespace": "not a valid namespace"}, # fails the canonical grammar
    ],
    ids=["missing", "integer", "empty", "invalid-grammar"],
)
def test_unattributable_record_fails_closed_for_whole_store(harness, commit_record):
    _seed(harness)
    assert _commit(harness.client, namespace=OTHER_NS, second=5)["status"] == "OK"
    harness.write(harness.records() + [{"commitRecord": commit_record, "state": {}}])
    client = harness.fresh_client()
    for namespace in (NS, OTHER_NS):
        response = _query(client, namespace=namespace)
        assert response["status"] == "ERROR", response
        assert response["error"]["class"] == "ExecutionError", response
        assert "cannot be attributed" in response["error"]["message"], response


def test_attributable_envelope_missing_state_is_rejected(harness):
    _seed(harness)
    _tamper(harness, -1, lambda e: e.pop("state"))
    response = _query(harness.fresh_client())
    assert response["status"] == "ERROR", response
    assert response["error"]["class"] == "ExecutionError", response
    assert "contains no State" in response["error"]["message"], response


def test_append_guard_rejects_valid_envelope_on_corrupted_history(harness, tmp_path):
    """Exercise the append-time check on its own, bypassing runtime reads.

    A valid next envelope is produced on a separate copy of the store. The
    original history is then corrupted in a way the head comparison alone
    would not notice (State edited, stored hashes intact), and the envelope
    is appended directly through the adapter.
    """
    assert _commit(harness.client)["status"] == "OK"
    genesis = harness.records()

    donor_store = InMemoryStore()
    donor_store._records[:] = json.loads(json.dumps(genesis))
    donor = MOPSLiteClient(adapter=donor_store)
    assert _update(donor)["status"] == "OK"
    incoming = json.loads(json.dumps(donor_store._records[-1]))
    assert incoming["commitRecord"]["oldState"] == genesis[-1]["commitRecord"]["newState"]

    _tamper(harness, 0, lambda e: e.__setitem__("state", {"style": "TAMPERED"}))
    before = harness.records()
    adapter = harness.fresh_client().adapter
    with pytest.raises(StorageIntegrityError):
        adapter.append_record(incoming)
    assert harness.records() == before


# --- LocalJSONStore only: storage that cannot be attributed to a Namespace ---

@pytest.mark.skipif(
    not hasattr(__import__("sys"), "get_int_max_str_digits"),
    reason="interpreter has no integer string-conversion limit",
)
def test_oversized_integer_in_store_is_reported_as_storage_error(tmp_path):
    import sys

    path = tmp_path / "store.jsonl"
    client = MOPSLiteClient(path=str(path))
    assert _commit(client)["status"] == "OK"
    digits = "9" * (sys.get_int_max_str_digits() + 1)
    with path.open("a", encoding="utf-8") as handle:
        handle.write('{"commitRecord": {"namespace": "a/b"}, "state": ' + digits + "}\n")
    response = _query(MOPSLiteClient(path=str(path)))
    assert response["status"] == "ERROR", response
    assert response["error"]["class"] == "ExecutionError", response
    assert "cannot be decoded as JSON" in response["error"]["message"], response


def test_parser_value_error_is_reported_as_storage_error(tmp_path, monkeypatch):
    import mops_lite.stores.local_json as local_json

    path = tmp_path / "store.jsonl"
    client = MOPSLiteClient(path=str(path))
    assert _commit(client)["status"] == "OK"

    def failing_loads(_text):
        raise ValueError("simulated parser failure")

    monkeypatch.setattr(local_json.json, "loads", failing_loads)
    response = _query(MOPSLiteClient(path=str(path)))
    assert response["status"] == "ERROR", response
    assert response["error"]["class"] == "ExecutionError", response
    assert "cannot be decoded as JSON" in response["error"]["message"], response


def test_invalid_utf8_is_reported_as_storage_error(tmp_path):
    path = tmp_path / "store.jsonl"
    client = MOPSLiteClient(path=str(path))
    assert _commit(client)["status"] == "OK"
    with path.open("ab") as handle:
        handle.write(b'{"commitRecord": {"namespace": "a/\xff\xfe"}}\n')
    response = _query(MOPSLiteClient(path=str(path)))
    assert response["status"] == "ERROR", response
    assert response["error"]["class"] == "ExecutionError", response
    assert "not valid UTF-8" in response["error"]["message"], response

@pytest.mark.parametrize("bad_line", ["{not json", "[1, 2, 3]", '{"state": {"style": "x"}}'])
def test_unattributable_line_fails_closed_for_whole_store(tmp_path, bad_line):
    path = tmp_path / "store.jsonl"
    client = MOPSLiteClient(path=str(path))
    assert _commit(client)["status"] == "OK"
    assert _commit(client, namespace=OTHER_NS, second=5)["status"] == "OK"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(bad_line + "\n")
    fresh = MOPSLiteClient(path=str(path))
    for namespace in (NS, OTHER_NS):
        response = _query(fresh, namespace=namespace)
        assert response["status"] == "ERROR", response
        assert response["error"]["class"] == "ExecutionError", response
