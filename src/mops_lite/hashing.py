from __future__ import annotations

import hashlib
import unicodedata
from typing import Any, Dict, Mapping

from .cnf_jcs import canonicalize


def _nfc(value: Any) -> Any:
    """Apply Unicode NFC recursively to strings and object member names."""
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, list):
        return [_nfc(item) for item in value]
    if isinstance(value, dict):
        out: Dict[Any, Any] = {}
        for key, item in value.items():
            normalised_key = (
                unicodedata.normalize("NFC", key)
                if isinstance(key, str)
                else key
            )
            if normalised_key in out:
                raise ValueError("NFC normalisation produced duplicate object keys")
            out[normalised_key] = _nfc(item)
        return out
    return value


def _sha256_prefixed(value: Any) -> str:
    canonical_bytes = canonicalize(_nfc(value)).encode("utf-8")
    return "sha256:" + hashlib.sha256(canonical_bytes).hexdigest()


def core_state_view(state: Any) -> Any:
    """Return State with only a top-level ``extensions`` member removed."""
    if not isinstance(state, dict) or "extensions" not in state:
        return state
    view = dict(state)
    del view["extensions"]
    return view


def compute_state_hash(state: Any, record_fields: Mapping[str, Any]) -> str:
    """Compute the canonical MOPS v1 StateHash.

    HashScope contains exactly ``namespace``, ``schemaVersion`` and ``payload``.
    Agent identity and all audit or adapter metadata are intentionally excluded.
    """
    namespace = record_fields.get("namespace")
    schema_version = record_fields.get("schemaVersion")
    if not isinstance(namespace, str) or not namespace:
        raise ValueError("record_fields must include a non-empty string namespace")
    if not isinstance(schema_version, str) or not schema_version:
        raise ValueError(
            "record_fields must include a non-empty string schemaVersion"
        )

    hash_scope = {
        "namespace": namespace,
        "schemaVersion": schema_version,
        "payload": core_state_view(state),
    }
    return _sha256_prefixed(hash_scope)


def commit_id(commit_record: Mapping[str, Any]) -> str:
    """Compute CommitID over one complete canonical Commit Record."""
    if not isinstance(commit_record, Mapping):
        raise TypeError("commit_record must be a mapping")
    if "commitId" in commit_record:
        raise ValueError("commitId is derived and must not be inside Commit Record")
    return _sha256_prefixed(dict(commit_record))


def request_fingerprint(request: Mapping[str, Any]) -> str:
    """Commit to one complete closed M-OP Request for retry deduplication."""
    if not isinstance(request, Mapping):
        raise TypeError("request must be a mapping")
    return _sha256_prefixed(dict(request))
