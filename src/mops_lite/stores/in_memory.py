from __future__ import annotations

import copy
import threading
from typing import Dict, List, Optional

from .base import (
    StorageAdapter,
    assert_append_precondition,
    envelope_namespace,
    verify_namespace_integrity,
)


class InMemoryStore(StorageAdapter):
    """Thread-safe in-memory adapter implementing atomic compare-and-append."""

    def __init__(self) -> None:
        self._records: List[Dict] = []
        self._lock = threading.RLock()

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
            self._records.append(copy.deepcopy(record))

    def _namespace_records_unlocked(self, namespace: str) -> List[Dict]:
        # Every record must be attributable to a valid Namespace; an
        # unattributable record fails the whole store closed.
        records = [
            envelope
            for envelope in self._records
            if envelope_namespace(envelope) == namespace
        ]
        verify_namespace_integrity(records)
        return records

    def get_history(self, namespace: str, key: Optional[str] = None) -> List[Dict]:
        with self._lock:
            return copy.deepcopy(self._namespace_records_unlocked(namespace))

    def get_head(self, namespace: str, key: Optional[str] = None) -> Optional[Dict]:
        with self._lock:
            history = self._namespace_records_unlocked(namespace)
            return copy.deepcopy(history[-1]) if history else None
