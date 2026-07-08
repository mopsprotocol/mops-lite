from __future__ import annotations

import json
import os
import threading
from typing import Dict, List, Optional

from .base import StorageAdapter, assert_append_precondition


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

    @staticmethod
    def _matches(envelope: Dict, namespace: str) -> bool:
        commit_record = envelope.get("commitRecord") or {}
        return commit_record.get("namespace") == namespace

    def _read_records_unlocked(self) -> List[Dict]:
        records: List[Dict] = []
        with open(self.path, "r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    records.append(json.loads(line))
        return records

    def append_record(self, record: Dict) -> None:
        incoming = record.get("commitRecord") or {}
        namespace = incoming.get("namespace")
        if not isinstance(namespace, str):
            raise ValueError("Commit Record namespace is missing or invalid")

        with self._lock:
            current = None
            for envelope in self._read_records_unlocked():
                if self._matches(envelope, namespace):
                    current = envelope
            assert_append_precondition(current, record)

            encoded = json.dumps(record, ensure_ascii=False, allow_nan=False)
            with open(self.path, "a", encoding="utf-8") as handle:
                handle.write(encoded + "\n")
                handle.flush()
                os.fsync(handle.fileno())

    def get_history(self, namespace: str, key: Optional[str] = None) -> List[Dict]:
        with self._lock:
            return [
                envelope
                for envelope in self._read_records_unlocked()
                if self._matches(envelope, namespace)
            ]

    def get_head(self, namespace: str, key: Optional[str] = None) -> Optional[Dict]:
        with self._lock:
            head = None
            for envelope in self._read_records_unlocked():
                if self._matches(envelope, namespace):
                    head = envelope
            return head
