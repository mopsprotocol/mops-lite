from __future__ import annotations

import copy
import re
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from .autoschema import infer_schema, infer_schema_def
from .contracts import validate_schema_version
from .hashing import commit_id, compute_state_hash
from .receipt import Receipt
from .record import CommitRecordV1
from .reference_validator import (
    ValidationError,
    gate_3_schema_correctness,
    prepare_state_for_validation,
    validate_candidate,
)
from .sanitize import sanitize_payload
from .stores.base import StorageAdapter
from .stores.local_json import LocalJSONStore
from .timestamps import normalize_timestamp


class MOPSLiteClient:
    """Minimal, opinionated MOPS-Lite client."""

    def __init__(
        self,
        *,
        store: str = "local_json",
        path: str = "./mops-lite.db.jsonl",
        adapter: Optional[StorageAdapter] = None,
    ):
        if adapter is not None:
            self.adapter = adapter
        elif store == "local_json":
            self.adapter = LocalJSONStore(path=path)
        else:
            raise ValueError(f"Unknown store: {store}")

    @staticmethod
    def _now_utc_ms_z() -> str:
        dt = datetime.now(timezone.utc)
        dt = dt.replace(microsecond=(dt.microsecond // 1000) * 1000)
        return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")

    @staticmethod
    def _normalise_timestamp_ms_z(timestamp: str) -> str:
        return normalize_timestamp(timestamp)

    @staticmethod
    def _schema(
        envelope: Optional[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        value = ((envelope or {}).get("adapterMeta") or {}).get("schemaDef")
        return copy.deepcopy(value) if isinstance(value, dict) else None

    @staticmethod
    def _bound_schema(
        history: List[Dict[str, Any]], version: str
    ) -> Optional[Dict[str, Any]]:
        for envelope in reversed(history):
            if (envelope.get("commitRecord") or {}).get("schemaVersion") == version:
                schema = MOPSLiteClient._schema(envelope)
                if schema is not None:
                    return schema
        return None

    @staticmethod
    def _has_constraints(value: Any) -> bool:
        if isinstance(value, Mapping):
            if value.get("constraints"):
                return True
            return any(
                MOPSLiteClient._has_constraints(item)
                for item in value.values()
            )
        if isinstance(value, list):
            return any(MOPSLiteClient._has_constraints(item) for item in value)
        return False

    @staticmethod
    def _schema_shape(value: Any) -> Any:
        if isinstance(value, Mapping):
            ignored = {"constraints", "default", "description"}
            return {
                key: MOPSLiteClient._schema_shape(item)
                for key, item in value.items()
                if key not in ignored
            }
        if isinstance(value, list):
            return [MOPSLiteClient._schema_shape(item) for item in value]
        return value

    @staticmethod
    def _next_auto_version(
        current: str, history: List[Dict[str, Any]]
    ) -> str:
        match = re.fullmatch(r"(.+)/v([1-9][0-9]*)", current)
        if not match:
            raise ValueError("Cannot evolve malformed auto schemaVersion")
        prefix, highest = match.group(1), int(match.group(2))
        pattern = re.compile(re.escape(prefix) + r"/v([1-9][0-9]*)")
        for envelope in history:
            found = pattern.fullmatch(
                str((envelope.get("commitRecord") or {}).get("schemaVersion"))
            )
            if found:
                highest = max(highest, int(found.group(1)))
        return f"{prefix}/v{highest + 1}"

    def preview_schema(self, payload: Any) -> Dict[str, Any]:
        return infer_schema(sanitize_payload(payload))

    def query(self, namespace: str, key: str) -> Optional[Dict[str, Any]]:
        envelope = self.adapter.get_head(namespace, key)
        if envelope is None:
            return None
        record = envelope["commitRecord"]
        return {
            "namespace": record["namespace"],
            "key": envelope["key"],
            "schemaVersion": record["schemaVersion"],
            "stateHash": record["newState"],
            "payload": envelope["state"],
            "commitId": envelope["commitId"],
            "timestamp": record["timestamp"],
        }

    def history(self, namespace: str, key: str) -> List[Dict[str, Any]]:
        return self.adapter.get_history(namespace, key)

    def _resolve_schema(
        self,
        cleaned: Any,
        namespace: str,
        key: str,
        schema_version: Optional[str],
        schema_def: Optional[Dict[str, Any]],
        history: List[Dict[str, Any]],
        previous_record: Optional[Dict[str, Any]],
        previous_schema: Optional[Dict[str, Any]],
    ) -> Tuple[str, Dict[str, Any], bool]:
        explicit = schema_version is not None
        if schema_version is None and schema_def is not None:
            schema_version = schema_def.get("version")
            explicit = True
        if schema_version is None:
            schema_version = (
                previous_record["schemaVersion"]
                if previous_record
                else f"auto/{namespace}/{key}/v1"
            )
        schema_version = validate_schema_version(schema_version)
        auto_requested = not explicit

        if (
            auto_requested
            and previous_record
            and previous_schema
            and cleaned is not None
            and schema_version.startswith("auto/")
        ):
            prepared = prepare_state_for_validation(cleaned, previous_schema)
            compatible, message = gate_3_schema_correctness(
                {"schemaVersion": schema_version}, prepared, previous_schema
            )
            inferred = infer_schema_def(
                prepared,
                schema_id=schema_version,
                version=schema_version,
            )
            same_core_schema = self._schema_shape(
                inferred.get("fields")
            ) == self._schema_shape(previous_schema.get("fields"))
            constrained = self._has_constraints(previous_schema)
            if constrained and not same_core_schema:
                raise ValueError(
                    "Constrained auto schema evolution requires an explicit "
                    "new schemaVersion and SchemaDef"
                )
            protected_failure = message.startswith(
                ("G3.1", "G3.6", "G3.8", "G3.9")
            )
            if (compatible and same_core_schema) or protected_failure or constrained:
                effective = previous_schema
            else:
                schema_version = self._next_auto_version(schema_version, history)
                effective = infer_schema_def(
                    prepared,
                    schema_id=schema_version,
                    version=schema_version,
                )
        else:
            bound = self._bound_schema(history, schema_version)
            if schema_def is not None:
                effective = copy.deepcopy(schema_def)
            elif bound is not None:
                effective = bound
            elif (
                previous_record
                and previous_schema
                and previous_record.get("schemaVersion") == schema_version
            ):
                effective = previous_schema
            elif cleaned is None:
                effective = {
                    "$id": (
                        schema_version
                        if schema_version.startswith("auto/")
                        else f"inline/{schema_version}"
                    ),
                    "version": schema_version,
                    "fields": {},
                }
            else:
                effective = infer_schema_def(
                    cleaned,
                    schema_id=(
                        schema_version
                        if schema_version.startswith("auto/")
                        else f"inline/{schema_version}"
                    ),
                    version=schema_version,
                )
            if bound is not None and effective != bound:
                raise ValueError(
                    f"schemaVersion '{schema_version}' is already bound "
                    "to a different SchemaDef"
                )

        if effective.get("version") != schema_version:
            raise ValueError("SchemaDef.version must match schemaVersion")
        return schema_version, effective, auto_requested

    def commit(
        self,
        payload: Any,
        *,
        namespace: str,
        key: str,
        operation: str = "COMMIT",
        schema_version: Optional[str] = None,
        schema_def: Optional[Dict[str, Any]] = None,
        agent: Optional[str] = None,
        policy_context: Optional[Dict[str, Any]] = None,
        provenance: Optional[Dict[str, Any]] = None,
        deny_keys: Optional[Iterable[str]] = None,
        deny_prefixes: Optional[Iterable[str]] = None,
        allow_keys: Optional[Iterable[str]] = None,
        timestamp: Optional[str] = None,
        meta: Optional[Dict[str, Any]] = None,
        sanitize: bool = True,
    ) -> Receipt:
        timestamp = (
            self._now_utc_ms_z()
            if timestamp is None
            else self._normalise_timestamp_ms_z(timestamp)
        )
        cleaned = (
            sanitize_payload(
                payload,
                deny_keys=deny_keys,
                deny_prefixes=deny_prefixes,
                allow_keys=allow_keys,
            )
            if sanitize
            else copy.deepcopy(payload)
        )
        history = self.adapter.get_history(namespace, key)
        previous_envelope = history[-1] if history else None
        previous_record = (
            previous_envelope["commitRecord"] if previous_envelope else None
        )
        previous_schema = self._schema(previous_envelope)
        old_state = previous_record["newState"] if previous_record else None
        if agent is None:
            agent = "sdk:mops-lite/0.1.0"

        schema_version, effective_schema, auto_requested = self._resolve_schema(
            cleaned,
            namespace,
            key,
            schema_version,
            schema_def,
            history,
            previous_record,
            previous_schema,
        )
        adapter_meta = dict(meta or {})
        if auto_requested and cleaned is not None:
            adapter_meta.setdefault("autoSchema", infer_schema(cleaned))

        prepared_state = prepare_state_for_validation(cleaned, effective_schema)
        new_state = compute_state_hash(
            prepared_state,
            {"namespace": namespace, "schemaVersion": schema_version},
        )
        record = CommitRecordV1(
            namespace,
            schema_version,
            old_state,
            new_state,
            operation,
            agent,
            timestamp,
            policy_context,
            provenance,
        ).to_dict()
        validation = validate_candidate(
            record,
            prepared_state,
            effective_schema,
            previous_record,
            state_is_prepared=True,
        )
        if not validation.ok:
            raise ValidationError(validation)

        cid = commit_id(record)
        adapter_meta["schemaDef"] = effective_schema
        adapter_meta["mopsValidation"] = {
            "gates": validation.gate_results,
            "result": "PASS",
        }
        self.adapter.append_record(
            {
                "key": key,
                "commitRecord": record,
                "state": validation.state,
                "commitId": cid,
                "adapterMeta": adapter_meta,
            }
        )
        return Receipt(
            commit_id=cid,
            state_hash=new_state,
            namespace=namespace,
            key=key,
            timestamp=timestamp,
            schema_version=schema_version,
            meta=adapter_meta,
        )
