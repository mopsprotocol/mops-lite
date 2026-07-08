from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, List, Mapping, Optional


class StorageConflictError(RuntimeError):
    """Raised when an atomic append observes a different namespace head."""


def assert_append_precondition(
    current: Optional[Mapping], incoming: Mapping
) -> None:
    """Validate the namespace compare-and-append precondition.

    Adapters MUST call this check while holding the same lock or transaction that
    protects the subsequent append. A genesis record is accepted only when the
    namespace has no current head and ``oldState`` is null. Every later record is
    accepted only when its ``oldState`` equals the current head's ``newState``.
    """

    incoming_record = incoming.get("commitRecord")
    if not isinstance(incoming_record, Mapping):
        raise ValueError("Adapter envelope must contain a Commit Record")
    if not isinstance(incoming_record.get("namespace"), str):
        raise ValueError("Commit Record namespace is missing or invalid")
    if "oldState" not in incoming_record:
        raise ValueError("Commit Record oldState is missing")

    incoming_old_state = incoming_record["oldState"]
    if current is None:
        if incoming_old_state is not None:
            raise StorageConflictError(
                "Storage head changed before append: genesis requires an absent head"
            )
        return

    current_record = current.get("commitRecord")
    if not isinstance(current_record, Mapping):
        raise ValueError("Persisted adapter envelope contains no Commit Record")
    if current_record.get("newState") != incoming_old_state:
        raise StorageConflictError(
            "Storage head changed before append: oldState does not match current head"
        )


class StorageAdapter(ABC):
    @abstractmethod
    def append_record(self, record: Dict) -> None:
        """Atomically compare the namespace head and append ``record``.

        The comparison and append MUST form one critical section or transaction,
        using :func:`assert_append_precondition` or equivalent semantics.
        """

        raise NotImplementedError

    @abstractmethod
    def get_head(self, namespace: str, key: Optional[str] = None) -> Optional[Dict]:
        raise NotImplementedError

    @abstractmethod
    def get_history(self, namespace: str, key: Optional[str] = None) -> List[Dict]:
        raise NotImplementedError
