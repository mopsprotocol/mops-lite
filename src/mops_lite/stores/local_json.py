from __future__ import annotations

import json
import os
import threading
from typing import Dict, List, Optional

from .base import (
    StorageAdapter,
    StorageIntegrityError,
    assert_append_precondition,
    envelope_namespace,
    verify_namespace_integrity,
)


_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: Dict[str, threading.RLock] = {}


def _lock_for_path(path: str) -> threading.RLock:
    with _LOCKS_GUARD:
        lock = _PATH_LOCKS.get(path)
        if lock is None:
            lock = threading.RLock()
            _PATH_LOCKS[path] = lock
        return lock


class LocalJSONStore(StorageAdapter):
    """JSONL append-only adapter with in-process atomic head comparison.

    This adapter is safe only among ``LocalJSONStore`` instances in the same
    Python process that resolve to the same file path. It does not provide
    cross-process file locking, distributed consensus, or multi-worker
    compare-and-append safety. Independent worker processes may fork a
    Namespace chain if they share the same JSONL file.

    Use this adapter for local evaluation and single-process reference
    execution only. Production or multi-process deployments require a
    transactional storage adapter that protects head comparison and append
    with the same cross-writer lock or transaction.
    """

    def __init__(self, path: str):
        self.path = os.path.realpath(os.path.abspath(path))
        self._lock = _lock_for_path(self.path)
        with self._lock:
            if not os.path.exists(self.path):
                with open(self.path, "w", encoding="utf-8"):
                    pass

    def _read_records_unlocked(self) -> List[Dict]:
        # A line that cannot be decoded, parsed or attributed to a valid
        # Namespace may be any Namespace's record. Fail closed for the whole
        # store rather than silently skipping it. Decoding and parse failures
        # are ValueError subclasses; they are converted so the canonical
        # boundary reports storage corruption as ERROR / ExecutionError, not
        # as an invalid request.
        records: List[Dict] = []
        line_number = 0
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                for line_number, line in enumerate(handle, start=1):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        envelope = json.loads(line)
                    except ValueError as exc:
                        # JSONDecodeError and any other parser-originated
                        # ValueError (e.g. integer-length limits) are storage
                        # faults, not request faults.
                        raise StorageIntegrityError(
                            f"Persisted store line {line_number} cannot be decoded as JSON"
                        ) from exc
                    envelope_namespace(envelope)
                    records.append(envelope)
        except UnicodeDecodeError as exc:
            raise StorageIntegrityError(
                f"Persisted store is not valid UTF-8 (after line {line_number})"
            ) from exc
        return records

    def _namespace_records_unlocked(self, namespace: str) -> List[Dict]:
        records = [
            envelope
            for envelope in self._read_records_unlocked()
            if envelope_namespace(envelope) == namespace
        ]
        verify_namespace_integrity(records)
        return records

    def append_record(self, record: Dict) -> None:
        incoming = record.get("commitRecord") or {}
        namespace = incoming.get("namespace")
        if not isinstance(namespace, str):
            raise ValueError("Commit Record namespace is missing or invalid")

        with self._lock:
            # Verify inside the same critical section as the head comparison
            # and append, so nothing is appended on top of a corrupted head.
            history = self._namespace_records_unlocked(namespace)
            current = history[-1] if history else None
            assert_append_precondition(current, record)

            encoded = json.dumps(record, ensure_ascii=False, allow_nan=False)
            with open(self.path, "a", encoding="utf-8") as handle:
                handle.write(encoded + "\n")
                handle.flush()
                os.fsync(handle.fileno())

    def get_history(self, namespace: str, key: Optional[str] = None) -> List[Dict]:
        with self._lock:
            return self._namespace_records_unlocked(namespace)

    def get_head(self, namespace: str, key: Optional[str] = None) -> Optional[Dict]:
        with self._lock:
            history = self._namespace_records_unlocked(namespace)
            return history[-1] if history else None
