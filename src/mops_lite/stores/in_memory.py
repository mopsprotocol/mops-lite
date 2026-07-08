from __future__ import annotations

import copy
import threading
from typing import Dict, List, Optional

from .base import StorageAdapter, assert_append_precondition


class InMemoryStore(StorageAdapter):
    """Thread-safe in-memory adapter implementing atomic compare-and-append."""

    def __init__(self) -> None:
        self._records: List[Dict] = []
        self._lock = threading.RLock()

    @staticmethod
    def _matches(envelope: Dict, namespace: str) -> bool:
        commit_record = envelope.get("commitRecord") or {}
        return commit_record.get("namespace") == namespace

    def append_record(self, record: Dict) -> None:
        incoming = record.get("commitRecord") or {}
        namespace = incoming.get("namespace")
        if not isinstance(namespace, str):
            raise ValueError("Commit Record namespace is missing or invalid")

        with self._lock:
            current = None
            for envelope in self._records:
                if self._matches(envelope, namespace):
                    current = envelope
            assert_append_precondition(current, record)
            self._records.append(copy.deepcopy(record))

    def get_history(self, namespace: str, key: Optional[str] = None) -> List[Dict]:
        with self._lock:
            return [
                copy.deepcopy(envelope)
                for envelope in self._records
                if self._matches(envelope, namespace)
            ]

    def get_head(self, namespace: str, key: Optional[str] = None) -> Optional[Dict]:
        with self._lock:
            for envelope in reversed(self._records):
                if self._matches(envelope, namespace):
                    return copy.deepcopy(envelope)
            return None
