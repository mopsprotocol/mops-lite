from __future__ import annotations

"""Install rc4 hardening over the base reference validator.

The base ``reference_validator`` module is intentionally kept as the small
structural validator, while this module applies the accepted rc4 closure rules
on package import. Public MOPS-Lite use imports ``mops_lite`` first, which
installs this hardening before callers reach ``mops_lite.reference_validator``.

The hardening layer closes the Auto-Schema persisted-field surface, removes the
legacy empty-array ``unknown`` sentinel from accepted Schema types, generalises
the existing-object requirement to UPDATE/DELETE/REDACT, and enforces terminal
State finality for all mutating operations.
"""

from typing import Any, Mapping, Optional, Tuple

from . import reference_validator as _validator
from .hashing import compute_state_hash


_INSTALLED = False
_ORIGINAL_GATE_3 = _validator.gate_3_schema_correctness
_ORIGINAL_GATE_4 = _validator.gate_4_operational_safety
_MUTATIONS = {"COMMIT", "UPDATE", "DELETE", "REDACT"}
_DESTRUCTIVE = {"DELETE", "REDACT"}


def _closed_gate_3_schema_correctness(
    record: Mapping[str, Any],
    state: Any,
    schema: Mapping[str, Any],
) -> Tuple[bool, str]:
    passed, message = _ORIGINAL_GATE_3(record, state, schema)
    if not passed or state is None or not isinstance(state, dict):
        return passed, message

    schema_fields = schema.get("fields")
    if not isinstance(schema_fields, Mapping):
        return passed, message

    for key in state:
        if key != "extensions" and key not in schema_fields:
            return False, f"G3.5 Fail: Undeclared field '{key}'"
    return passed, message


def _is_terminal_prior(prior_record: Optional[Mapping[str, Any]]) -> bool:
    if not isinstance(prior_record, Mapping):
        return False
    if prior_record.get("operation") not in _DESTRUCTIVE:
        return False
    try:
        terminal_hash = compute_state_hash(None, prior_record)
    except Exception:
        return False
    return prior_record.get("newState") == terminal_hash


def _existing_object_gate_4_operational_safety(
    record: Mapping[str, Any],
    state: Any,
    prior_record: Optional[Mapping[str, Any]] = None,
) -> Tuple[bool, str]:
    operation = record.get("operation")

    if operation in {"UPDATE", "DELETE", "REDACT"} and prior_record is None:
        return False, f"G4.5 Fail: {operation} requires an existing Memory Object"

    if operation in _MUTATIONS and _is_terminal_prior(prior_record):
        return False, f"G4.4 Fail: {operation} cannot mutate a terminal State"

    if operation == "DELETE":
        if state is not None:
            return False, "G4.2 Fail: DELETE requires the canonical null tombstone"
        if not isinstance(record.get("policyContext"), Mapping):
            return False, "G4.2 Fail: DELETE requires Object-valued policyContext"

    if operation == "REDACT":
        if state is not None:
            return False, "G4.3 Fail: REDACT requires the canonical null tombstone"
        if not isinstance(record.get("policyContext"), Mapping):
            return False, "G4.3 Fail: REDACT requires Object-valued policyContext"

    return _ORIGINAL_GATE_4(record, state, prior_record)


def install_rc4_hardening() -> None:
    global _INSTALLED
    if _INSTALLED:
        return

    _validator.SCHEMA_TYPES.discard("unknown")
    _validator.gate_3_schema_correctness = _closed_gate_3_schema_correctness
    _validator.gate_4_operational_safety = _existing_object_gate_4_operational_safety
    _INSTALLED = True
