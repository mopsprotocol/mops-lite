from __future__ import annotations

import copy
import re
from typing import Any, Dict, Mapping, Optional, Type

from .autoschema import infer_schema
from .hashing import request_fingerprint
from .protocol import StatePreconditionError, error_response, validate_request
from .receipt import Receipt
from .sanitize import sanitize_payload
from .timestamps import normalize_timestamp

_KEY = re.compile(r"^[A-Za-z0-9_.:-]+$")
_MUTATIONS = {"COMMIT", "UPDATE", "DELETE", "REDACT"}
_EXISTING_ONLY = {"UPDATE", "DELETE", "REDACT"}
_DESTRUCTIVE = {"DELETE", "REDACT"}
_UNSET = object()


def _schema(envelope: Optional[Mapping[str, Any]]) -> Optional[Dict[str, Any]]:
    value = ((envelope or {}).get("adapterMeta") or {}).get("schemaDef")
    return copy.deepcopy(value) if isinstance(value, dict) else None


def _receipt(envelope: Mapping[str, Any]) -> Receipt:
    record = envelope["commitRecord"]
    return Receipt(
        commit_id=envelope["commitId"],
        state_hash=record["newState"],
        namespace=record["namespace"],
        key=envelope.get("key", "current"),
        timestamp=record["timestamp"],
        schema_version=record["schemaVersion"],
        meta=copy.deepcopy(envelope.get("adapterMeta") or {}),
    )


def _bound_key(history: list[Dict[str, Any]]) -> Optional[str]:
    keys = {str(item.get("key")) for item in history if item.get("key") is not None}
    if len(keys) > 1:
        raise ValueError("Namespace has conflicting adapter-local key bindings")
    return next(iter(keys)) if keys else None


def _projection(envelope: Mapping[str, Any], include_key: bool = False) -> Dict[str, Any]:
    record = envelope["commitRecord"]
    value = {
        "namespace": record["namespace"],
        "schemaVersion": record["schemaVersion"],
        "stateHash": record["newState"],
        "payload": copy.deepcopy(envelope.get("state")),
        "commitId": envelope["commitId"],
        "timestamp": record["timestamp"],
    }
    if include_key:
        value["key"] = envelope.get("key")
    return value


def _outcome_envelope(self: Any, namespace: str, commit_id: str) -> Dict[str, Any]:
    """Resolve the exact persisted adapter envelope for a mutation outcome."""
    for envelope in reversed(self.adapter.get_history(namespace)):
        if envelope.get("commitId") == commit_id:
            return envelope
    raise RuntimeError("Committed mutation outcome is missing from adapter history")


def _incoming_expected_prior_head(
    envelope: Optional[Mapping[str, Any]], fingerprint: str
) -> Any:
    """Bind an incoming request to the head it is expected to follow.

    A current-head retry recovers its original binding from the accepted outcome.
    A new attempt binds to the current accepted head and must be revalidated.
    """
    if envelope is None:
        return None
    record = envelope["commitRecord"]
    metadata = envelope.get("adapterMeta") or {}
    if metadata.get("requestFingerprint") == fingerprint:
        return metadata.get("expectedPriorHead")
    return record.get("newState")


def install_rc4_corrections(client_cls: Type[Any]) -> None:
    if getattr(client_cls, "_rc4_corrections_installed", False):
        return

    original_commit = client_cls.commit

    def commit(
        self: Any,
        payload: Any,
        *,
        namespace: str,
        key: Optional[str] = None,
        operation: str = "COMMIT",
        schema_version: Optional[str] = None,
        schema_def: Optional[Dict[str, Any]] = None,
        agent: Optional[str] = None,
        policy_context: Optional[Dict[str, Any]] = None,
        provenance: Optional[Dict[str, Any]] = None,
        deny_keys: Optional[Any] = None,
        deny_prefixes: Optional[Any] = None,
        allow_keys: Optional[Any] = None,
        timestamp: Optional[str] = None,
        meta: Optional[Dict[str, Any]] = None,
        sanitize: bool = True,
        _request_fingerprint: Optional[str] = None,
        _expected_prior_head: Any = _UNSET,
    ) -> Receipt:
        if operation not in _MUTATIONS:
            return original_commit(
                self,
                payload,
                namespace=namespace,
                key=key or "current",
                operation=operation,
                schema_version=schema_version,
                schema_def=schema_def,
                agent=agent,
                policy_context=policy_context,
                provenance=provenance,
                deny_keys=deny_keys,
                deny_prefixes=deny_prefixes,
                allow_keys=allow_keys,
                timestamp=timestamp,
                meta=meta,
                sanitize=sanitize,
            )
        if not isinstance(agent, str) or not agent.strip():
            raise ValueError("Agent Identity must be supplied explicitly")
        if timestamp is None:
            raise ValueError("Request timestamp must be supplied explicitly")
        canonical_timestamp = normalize_timestamp(timestamp)

        history = self.adapter.get_history(namespace)
        previous_envelope = history[-1] if history else None
        previous_record = previous_envelope["commitRecord"] if previous_envelope else None
        previous_schema = _schema(previous_envelope)
        existing_key = _bound_key(history)
        if key is None:
            key = existing_key or "current"
        if not isinstance(key, str) or not _KEY.fullmatch(key):
            raise ValueError("Adapter-local key is invalid")
        if existing_key is not None and key != existing_key:
            raise ValueError("Namespace is already bound to a different adapter-local key")

        cleaned_request = (
            sanitize_payload(
                payload,
                deny_keys=deny_keys,
                deny_prefixes=deny_prefixes,
                allow_keys=allow_keys,
            )
            if sanitize
            else copy.deepcopy(payload)
        )
        effective_payload = copy.deepcopy(cleaned_request)
        resolved_version = schema_version
        resolved_schema = copy.deepcopy(schema_def) if schema_def is not None else None
        auto_requested = False

        if operation in _EXISTING_ONLY:
            if previous_record is None or previous_schema is None:
                raise ValueError(f"{operation} requires an existing Memory Object")
            active_version = previous_record["schemaVersion"]
            if schema_version is not None and schema_version != active_version:
                raise ValueError(
                    f"{operation} schemaVersion must equal the active binding '{active_version}'"
                )
            if schema_def is not None and schema_def != previous_schema:
                raise ValueError(f"{operation} cannot replace the active SchemaDef")
            resolved_version = active_version
            resolved_schema = previous_schema

        if operation == "UPDATE":
            previous_state = previous_envelope.get("state") if previous_envelope else None
            if previous_state is None:
                raise StatePreconditionError("UPDATE cannot mutate a terminal State")
            if not isinstance(previous_state, dict) or not isinstance(cleaned_request, dict):
                raise ValueError("UPDATE requires object State and object payload")
            schema_fields = resolved_schema.get("fields", {}) if resolved_schema else {}
            if set(cleaned_request) - set(schema_fields) - {"extensions"}:
                raise ValueError(
                    "Constrained auto schema evolution requires an explicit new schemaVersion and SchemaDef"
                )
            effective_payload = copy.deepcopy(previous_state)
            effective_payload.update(cleaned_request)
        elif operation in _DESTRUCTIVE:
            if cleaned_request is not None:
                raise ValueError(f"{operation} requires the canonical null tombstone")
            if not isinstance(policy_context, Mapping):
                raise ValueError(f"{operation} requires Object-valued policyContext")
            effective_payload = None
        else:
            resolved_version, resolved_schema, auto_requested = self._resolve_schema(
                effective_payload,
                namespace,
                key,
                schema_version,
                schema_def,
                history,
                previous_record,
                previous_schema,
            )

        helper_request: Dict[str, Any] = {
            "mop_version": "1.0",
            "namespace": namespace,
            "operation": operation,
            "context": {"agent_id": agent, "timestamp": canonical_timestamp},
            "schemaVersion": resolved_version,
        }
        if operation in {"COMMIT", "UPDATE"}:
            helper_request["payload"] = cleaned_request
        if policy_context is not None:
            helper_request["policyContext"] = copy.deepcopy(policy_context)
        if provenance is not None:
            helper_request["provenance"] = copy.deepcopy(provenance)

        fingerprint = _request_fingerprint or request_fingerprint(helper_request)
        current_head = previous_record.get("newState") if previous_record else None
        incoming_expected_prior_head = (
            _incoming_expected_prior_head(previous_envelope, fingerprint)
            if _expected_prior_head is _UNSET
            else _expected_prior_head
        )

        if previous_envelope is not None:
            head_meta = previous_envelope.get("adapterMeta") or {}
            if (
                head_meta.get("requestFingerprint") == fingerprint
                and incoming_expected_prior_head == previous_record.get("oldState")
            ):
                return _receipt(previous_envelope)

        adapter_meta = dict(meta or {})
        adapter_meta["requestFingerprint"] = fingerprint
        adapter_meta["expectedPriorHead"] = current_head
        if auto_requested and cleaned_request is not None:
            adapter_meta.setdefault("autoSchema", infer_schema(cleaned_request))

        return original_commit(
            self,
            effective_payload,
            namespace=namespace,
            key=key,
            operation=operation,
            schema_version=resolved_version,
            schema_def=resolved_schema,
            agent=agent,
            policy_context=policy_context,
            provenance=provenance,
            timestamp=canonical_timestamp,
            meta=adapter_meta,
            sanitize=False,
        )

    def _head(self: Any, namespace: str) -> Dict[str, Any]:
        history = self.adapter.get_history(namespace)
        if not history:
            raise ValueError(f"Namespace '{namespace}' does not exist")
        _bound_key(history)
        return history[-1]

    def query(self: Any, namespace: str) -> Any:
        """Return the current semantic State for the canonical Namespace."""
        return copy.deepcopy(_head(self, namespace).get("state"))

    def query_local(self: Any, namespace: str, key: str) -> Optional[Dict[str, Any]]:
        """Adapter-local diagnostic lookup; not part of the canonical M-OP API."""
        history = self.adapter.get_history(namespace)
        for envelope in reversed(history):
            if envelope.get("key") == key:
                return _projection(envelope, include_key=True)
        return None

    def history(self: Any, namespace: str, *_legacy_key: str) -> list[Dict[str, Any]]:
        records = self.adapter.get_history(namespace)
        _bound_key(records)
        return records

    def execute(self: Any, request: Mapping[str, Any]) -> Dict[str, Any]:
        try:
            admitted = validate_request(request)
            operation = admitted["operation"]
            namespace = admitted["namespace"]
            context = admitted["context"]
            if operation in _MUTATIONS:
                fingerprint = request_fingerprint(admitted)
                expected_prior_head = _incoming_expected_prior_head(
                    self.adapter.get_head(namespace), fingerprint
                )
                receipt = self.commit(
                    admitted.get("payload"),
                    namespace=namespace,
                    operation=operation,
                    schema_version=admitted.get("schemaVersion"),
                    agent=context["agent_id"],
                    policy_context=admitted.get("policyContext"),
                    provenance=admitted.get("provenance"),
                    timestamp=context["timestamp"],
                    sanitize=False,
                    _request_fingerprint=fingerprint,
                    _expected_prior_head=expected_prior_head,
                )
                outcome = _outcome_envelope(self, namespace, receipt.commit_id)
                return {
                    "status": "OK",
                    "state": copy.deepcopy(outcome.get("state")),
                    "metadata": {
                        "commitId": receipt.commit_id,
                        "stateHash": receipt.state_hash,
                        "schemaVersion": receipt.schema_version,
                        "timestamp": receipt.timestamp,
                    },
                }
            if operation == "QUERY":
                if "targetSchemaVersion" in admitted:
                    raise RuntimeError(
                        "QUERY targetSchemaVersion projection is unavailable in the starter client"
                    )
                envelope = _head(self, namespace)
                record = envelope["commitRecord"]
                return {
                    "status": "OK",
                    "state": copy.deepcopy(envelope.get("state")),
                    "metadata": {
                        "schemaVersion": record["schemaVersion"],
                        "stateHash": record["newState"],
                        "commitId": envelope["commitId"],
                        "timestamp": record["timestamp"],
                    },
                }
            if operation == "HISTORY":
                records = self.history(namespace)
                if not records:
                    raise ValueError(f"Namespace '{namespace}' does not exist")
                return {
                    "status": "OK",
                    "history": [item["commitRecord"] for item in records],
                }
            raise RuntimeError("RENDER is not implemented by the starter client")
        except Exception as exc:
            return error_response(exc)

    client_cls.commit = commit
    client_cls.query = query
    client_cls.query_local = query_local
    client_cls.history = history
    client_cls.execute = execute
    client_cls._rc4_corrections_installed = True
