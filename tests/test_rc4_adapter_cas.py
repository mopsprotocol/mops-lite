import copy
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from mops_lite import MOPSLiteClient
from mops_lite.stores import (
    InMemoryStore,
    LocalJSONStore,
    StorageAdapter,
    StorageConflictError,
)


STORE_KINDS = ["local_json", "in_memory"]
RACE_PAIRS = [
    ("UPDATE", "UPDATE"),
    ("UPDATE", "DELETE"),
    ("UPDATE", "REDACT"),
    ("DELETE", "REDACT"),
]


def _context(second, agent="agent:test"):
    return {
        "agent_id": agent,
        "timestamp": f"2026-01-01T00:00:{second:02d}.000Z",
    }


def _genesis_request(namespace):
    return {
        "mop_version": "1.0",
        "namespace": namespace,
        "operation": "COMMIT",
        "context": _context(0, "agent:genesis"),
        "schemaVersion": "1.0",
        "payload": {"value": 0},
    }


def _mutation_request(namespace, operation, *, second, agent, value):
    request = {
        "mop_version": "1.0",
        "namespace": namespace,
        "operation": operation,
        "context": _context(second, agent),
    }
    if operation == "UPDATE":
        request["payload"] = {"value": value}
    else:
        request["policyContext"] = {"reason": f"{operation.lower()} race"}
    return request


def _store_connections(tmp_path, kind, name):
    if kind == "in_memory":
        shared = InMemoryStore()
        return shared, shared, shared

    path = str(tmp_path / f"{name}.jsonl")
    return LocalJSONStore(path), LocalJSONStore(path), LocalJSONStore(path)


class _OneShotBarrierAdapter(StorageAdapter):
    """Pause the first append after runtime validation but before adapter CAS."""

    def __init__(self, inner, barrier):
        self._inner = inner
        self._barrier = barrier
        self._armed = True
        self._guard = threading.Lock()

    def append_record(self, record):
        with self._guard:
            wait = self._armed
            self._armed = False
        if wait:
            self._barrier.wait(timeout=10)
        self._inner.append_record(record)

    def get_head(self, namespace, key=None):
        return self._inner.get_head(namespace, key)

    def get_history(self, namespace, key=None):
        return self._inner.get_history(namespace, key)


def _execute_race(left_client, left_request, right_client, right_request):
    with ThreadPoolExecutor(max_workers=2) as executor:
        left_future = executor.submit(left_client.execute, left_request)
        right_future = executor.submit(right_client.execute, right_request)
        return left_future.result(), right_future.result()


@pytest.mark.parametrize("store_kind", STORE_KINDS)
@pytest.mark.parametrize("left_operation,right_operation", RACE_PAIRS)
def test_competing_mutations_allow_exactly_one_atomic_append(
    tmp_path, store_kind, left_operation, right_operation
):
    namespace = (
        f"race/{store_kind}/{left_operation.lower()}-{right_operation.lower()}"
    )
    setup_store, left_store, right_store = _store_connections(
        tmp_path,
        store_kind,
        f"{left_operation.lower()}-{right_operation.lower()}",
    )
    setup_client = MOPSLiteClient(adapter=setup_store)
    assert setup_client.execute(_genesis_request(namespace))["status"] == "OK"

    barrier = threading.Barrier(2)
    left_client = MOPSLiteClient(
        adapter=_OneShotBarrierAdapter(left_store, barrier)
    )
    right_client = MOPSLiteClient(
        adapter=_OneShotBarrierAdapter(right_store, barrier)
    )
    left_request = _mutation_request(
        namespace,
        left_operation,
        second=1,
        agent="agent:left",
        value=1,
    )
    right_request = _mutation_request(
        namespace,
        right_operation,
        second=1,
        agent="agent:right",
        value=2,
    )

    results = _execute_race(
        left_client, left_request, right_client, right_request
    )
    accepted = [result for result in results if result["status"] == "OK"]
    rejected = [result for result in results if result["status"] == "CONFLICT"]

    assert len(accepted) == 1
    assert len(rejected) == 1
    assert rejected[0]["error"]["class"] == "StateConflictError"
    assert "Storage head changed before append" in rejected[0]["error"]["message"]

    history = setup_client.history(namespace)
    assert len(history) == 2
    assert history[1]["commitRecord"]["oldState"] == history[0]["commitRecord"][
        "newState"
    ]


@pytest.mark.parametrize("store_kind", STORE_KINDS)
def test_destructive_race_preserves_terminal_idempotency(tmp_path, store_kind):
    namespace = f"race/{store_kind}/destructive-finality"
    setup_store, delete_store, redact_store = _store_connections(
        tmp_path, store_kind, "destructive-finality"
    )
    setup_client = MOPSLiteClient(adapter=setup_store)
    assert setup_client.execute(_genesis_request(namespace))["status"] == "OK"

    barrier = threading.Barrier(2)
    delete_client = MOPSLiteClient(
        adapter=_OneShotBarrierAdapter(delete_store, barrier)
    )
    redact_client = MOPSLiteClient(
        adapter=_OneShotBarrierAdapter(redact_store, barrier)
    )
    delete_request = _mutation_request(
        namespace,
        "DELETE",
        second=1,
        agent="agent:delete",
        value=1,
    )
    redact_request = _mutation_request(
        namespace,
        "REDACT",
        second=1,
        agent="agent:redact",
        value=2,
    )

    delete_result, redact_result = _execute_race(
        delete_client, delete_request, redact_client, redact_request
    )
    outcomes = [
        (delete_request, delete_result),
        (redact_request, redact_result),
    ]
    winner_request, winner_result = next(
        item for item in outcomes if item[1]["status"] == "OK"
    )
    loser_result = next(
        result for _, result in outcomes if result["status"] == "CONFLICT"
    )

    assert winner_result["state"] is None
    assert loser_result["error"]["class"] == "StateConflictError"
    assert len(setup_client.history(namespace)) == 2

    retry_client = MOPSLiteClient(adapter=setup_store)
    assert retry_client.execute(copy.deepcopy(winner_request)) == winner_result
    history = setup_client.history(namespace)
    assert len(history) == 2
    assert history[-1]["state"] is None


@pytest.mark.parametrize("store_kind", STORE_KINDS)
def test_retry_after_head_advance_is_revalidated_not_deduplicated(
    tmp_path, store_kind
):
    namespace = f"retry/{store_kind}/advanced-head"
    setup_store, _, _ = _store_connections(
        tmp_path, store_kind, "advanced-head"
    )
    client = MOPSLiteClient(adapter=setup_store)
    assert client.execute(_genesis_request(namespace))["status"] == "OK"

    original_request = _mutation_request(
        namespace,
        "UPDATE",
        second=1,
        agent="agent:original",
        value=1,
    )
    original_result = client.execute(original_request)
    assert original_result["status"] == "OK"

    assert client.execute(copy.deepcopy(original_request)) == original_result
    assert len(client.history(namespace)) == 2

    intervening_request = _mutation_request(
        namespace,
        "UPDATE",
        second=2,
        agent="agent:intervening",
        value=2,
    )
    intervening_result = client.execute(intervening_request)
    assert intervening_result["status"] == "OK"
    head_before_retry = client.history(namespace)[-1]["commitRecord"]["newState"]

    delayed_retry = client.execute(copy.deepcopy(original_request))
    assert delayed_retry != original_result
    assert delayed_retry.get("metadata", {}).get("commitId") != original_result[
        "metadata"
    ]["commitId"]

    history = client.history(namespace)
    if delayed_retry["status"] == "OK":
        assert len(history) == 4
        assert history[-1]["commitRecord"]["oldState"] == head_before_retry
    else:
        assert len(history) == 3
        assert "error" in delayed_retry


@pytest.mark.parametrize("store_kind", STORE_KINDS)
def test_adapter_cas_rejection_leaves_history_unchanged(tmp_path, store_kind):
    namespace = f"adapter/{store_kind}/cas"
    setup_store, _, _ = _store_connections(tmp_path, store_kind, "adapter-cas")
    client = MOPSLiteClient(adapter=setup_store)
    assert client.execute(_genesis_request(namespace))["status"] == "OK"

    before = client.history(namespace)
    stale_genesis = copy.deepcopy(before[0])
    stale_genesis["commitId"] = "stale-duplicate"

    with pytest.raises(StorageConflictError):
        setup_store.append_record(stale_genesis)

    assert client.history(namespace) == before

    invalid_genesis = copy.deepcopy(stale_genesis)
    invalid_genesis["commitRecord"]["namespace"] = f"{namespace}/new"
    invalid_genesis["commitRecord"]["oldState"] = before[0]["commitRecord"][
        "newState"
    ]

    with pytest.raises(StorageConflictError):
        setup_store.append_record(invalid_genesis)

    assert setup_store.get_history(f"{namespace}/new") == []


@pytest.mark.parametrize("store_kind", STORE_KINDS)
def test_canonical_responses_do_not_leak_adapter_envelope_metadata(
    tmp_path, store_kind
):
    namespace = f"adapter/{store_kind}/boundary"
    setup_store, _, _ = _store_connections(tmp_path, store_kind, "boundary")
    client = MOPSLiteClient(adapter=setup_store)
    commit_result = client.execute(_genesis_request(namespace))
    assert commit_result["status"] == "OK"

    query_result = client.execute(
        {
            "mop_version": "1.0",
            "namespace": namespace,
            "operation": "QUERY",
            "context": _context(1),
        }
    )
    history_result = client.execute(
        {
            "mop_version": "1.0",
            "namespace": namespace,
            "operation": "HISTORY",
            "context": _context(1),
        }
    )

    assert query_result["status"] == "OK"
    assert set(query_result["metadata"]) == {
        "schemaVersion",
        "stateHash",
        "commitId",
        "timestamp",
    }
    assert history_result["status"] == "OK"
    assert len(history_result["history"]) == 1
    assert "adapterMeta" not in history_result["history"][0]
    assert "key" not in history_result["history"][0]
    assert "state" not in history_result["history"][0]


def test_local_json_and_in_memory_store_persist_identical_envelopes(tmp_path):
    namespace = "adapter/equivalence"
    local_client = MOPSLiteClient(
        adapter=LocalJSONStore(str(tmp_path / "equivalence.jsonl"))
    )
    memory_client = MOPSLiteClient(adapter=InMemoryStore())
    requests = [
        _genesis_request(namespace),
        _mutation_request(
            namespace,
            "UPDATE",
            second=1,
            agent="agent:update",
            value=1,
        ),
    ]

    local_results = [local_client.execute(copy.deepcopy(item)) for item in requests]
    memory_results = [memory_client.execute(copy.deepcopy(item)) for item in requests]

    assert local_results == memory_results
    assert local_client.history(namespace) == memory_client.history(namespace)
