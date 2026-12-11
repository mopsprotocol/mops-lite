from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, Iterable, List, Mapping, Optional

from ..reference_validator import REGEX_NAMESPACE, gate_2_cryptographic_verification


class StorageConflictError(RuntimeError):
    """Raised when an atomic append observes a different namespace head."""


class StorageIntegrityError(RuntimeError):
    """Raised when persisted storage fails retrieval-time integrity verification.

    rc4 §3.5.2 requires adapters to validate stored StateHash values upon
    retrieval, and §3.6.9 requires mismatched or tampered StateInstances to be
    rejected. This is deliberately not a ``ValueError``: the canonical boundary
    reports it as ``ERROR`` / ``ExecutionError`` rather than as an invalid
    request, and it never introduces a new canonical error class.
    """


def envelope_namespace(envelope: object) -> str:
    """Return the Namespace a persisted envelope belongs to, or fail closed.

    An envelope that is not an object, has no Commit Record, or whose Commit
    Record lacks a Namespace valid under the canonical grammar cannot be
    attributed to any Namespace. It might be any Namespace's record, so it is
    never silently skipped: it raises ``StorageIntegrityError`` and the
    adapter fails closed for the whole store. Only attribution is checked
    here; StateHash verification stays limited to the requested Namespace.
    """

    if not isinstance(envelope, Mapping):
        raise StorageIntegrityError("Persisted adapter envelope is not an object")
    record = envelope.get("commitRecord")
    if not isinstance(record, Mapping):
        raise StorageIntegrityError("Persisted adapter envelope contains no Commit Record")
    namespace = record.get("namespace")
    if not isinstance(namespace, str) or not REGEX_NAMESPACE.fullmatch(namespace):
        raise StorageIntegrityError(
            "Persisted Commit Record has no valid Namespace and cannot be attributed"
        )
    return namespace


def verify_envelope_integrity(envelope: object) -> None:
    """Verify one persisted envelope's State against its stored StateHash.

    The stored ``commitRecord.newState`` remains authoritative and is never
    replaced or rewritten (rc4 §3.5.4). A temporary StateHash is computed with
    the same canonical routine used by admission Gate 2 and compared with it.
    The check covers exactly the canonical HashScope; the top-level
    ``extensions`` member is excluded from StateHash and therefore from this
    verification. Valid DELETE/REDACT tombstones (null State) verify normally.
    """

    if not isinstance(envelope, Mapping):
        raise StorageIntegrityError("Persisted adapter envelope is not an object")
    record = envelope.get("commitRecord")
    if not isinstance(record, Mapping):
        raise StorageIntegrityError("Persisted adapter envelope contains no Commit Record")
    if "state" not in envelope:
        raise StorageIntegrityError("Persisted adapter envelope contains no State")
    passed, message = gate_2_cryptographic_verification(record, envelope["state"])
    if not passed:
        raise StorageIntegrityError(
            f"Retrieval-time StateHash verification failed for Namespace "
            f"'{record.get('namespace')}': {message}"
        )


def verify_namespace_integrity(envelopes: Iterable[object]) -> None:
    """Verify every persisted envelope of one Namespace (fail closed).

    The reference adapters verify the whole Namespace history on every
    retrieval. This is a conservative starter-SDK policy, not a statement that
    rc4 requires a full-history scan; its cost grows with history length.
    Verification never repairs, rewrites, reorders or discards records.
    """

    for envelope in envelopes:
        verify_envelope_integrity(envelope)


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
