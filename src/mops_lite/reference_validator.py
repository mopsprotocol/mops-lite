from __future__ import annotations

import copy
import json
import math
import re
import sys
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Callable, Dict, Mapping, Optional, Sequence, Tuple

from .contracts import is_valid_schema_version
from .hashing import compute_state_hash
from .timestamps import is_canonical_timestamp, normalize_timestamp

REGEX_NAMESPACE = re.compile(r"^[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*$")
REGEX_STATEHASH = re.compile(r"^sha256:[a-f0-9]{64}$")
REGEX_INTEGER_STRING = re.compile(r"^-?(?:0|[1-9][0-9]*)$")
REGEX_NUMBER_STRING = re.compile(
    r"^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?$"
)

REQUIRED_FIELDS_CANDIDATE = {
    "namespace",
    "operation",
    "agent",
    "timestamp",
    "schemaVersion",
    "oldState",
    "newState",
}
OPTIONAL_FIELDS_CANDIDATE = {"policyContext", "provenance"}
ALLOWED_FIELDS_CANDIDATE = REQUIRED_FIELDS_CANDIDATE | OPTIONAL_FIELDS_CANDIDATE

INT64_MIN = -(2**63)
INT64_MAX = 2**63 - 1
SCHEMA_TYPES = {
    "string",
    "number",
    "integer",
    "boolean",
    "object",
    "array",
    "timestamp",
    "null",
    "unknown",
}
SUPPORTED_CONSTRAINT_RULES = {
    "min",
    "minimum",
    "max",
    "maximum",
    "non_negative",
    "regex",
    "allowed_values",
    "enum",
    "min_length",
    "max_length",
    "required_fields",
    "forbid_fields",
    "exactly_one_of",
}


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    failed_gate: Optional[int]
    message: str
    state: Any
    gate_results: Dict[str, str]


class ValidationError(ValueError):
    """Raised when a candidate write fails one of MOPS Gates 1-4."""

    def __init__(self, result: ValidationResult):
        self.result = result
        gate = f"Gate {result.failed_gate}" if result.failed_gate else "Validation"
        super().__init__(f"{gate} rejected candidate write: {result.message}")


def gate_1_structural_integrity(
    record: Mapping[str, Any],
    prior_record: Optional[Mapping[str, Any]] = None,
) -> Tuple[bool, str]:
    if not isinstance(record, Mapping):
        return False, "G1.1 Fail: Commit Record must be an object"
    missing = REQUIRED_FIELDS_CANDIDATE - set(record)
    if missing:
        return False, f"G1.1 Fail: Missing fields {sorted(missing)}"
    unexpected = set(record) - ALLOWED_FIELDS_CANDIDATE
    if unexpected:
        return False, f"G1.1 Fail: Non-canonical fields {sorted(unexpected)}"

    operation = record.get("operation")
    if operation not in {"COMMIT", "UPDATE", "DELETE", "REDACT"}:
        return False, f"G1.2 Fail: Invalid operation {operation}"
    if not is_canonical_timestamp(record.get("timestamp")):
        return False, "G1.3 Fail: Invalid canonical timestamp"

    namespace = record.get("namespace")
    if not isinstance(namespace, str) or not REGEX_NAMESPACE.fullmatch(namespace):
        return False, "G1.4 Fail: Invalid namespace format"
    if not is_valid_schema_version(record.get("schemaVersion")):
        return False, "G1.4 Fail: Invalid schemaVersion format"
    if not isinstance(record.get("agent"), str):
        return False, "G1.4 Fail: Agent identity must be a string"
    for field in OPTIONAL_FIELDS_CANDIDATE:
        if field in record and not isinstance(record[field], dict):
            return False, f"G1.4 Fail: {field} must be a JSON object"

    new_state = record.get("newState")
    if not isinstance(new_state, str) or not REGEX_STATEHASH.fullmatch(new_state):
        return False, "G1.4 Fail: newState hash syntax invalid"

    old_state = record.get("oldState")
    if prior_record is None:
        if old_state is not None:
            return False, "G1.6 Fail: Genesis record oldState MUST be null"
    else:
        if not isinstance(old_state, str) or not REGEX_STATEHASH.fullmatch(old_state):
            return False, "G1.5 Fail: oldState hash syntax invalid for non-Genesis"
        if old_state != prior_record.get("newState"):
            return False, "G1.5 Fail: Chain break; oldState != prior newState"
    return True, "PASS"


def gate_2_cryptographic_verification(
    record: Mapping[str, Any], state: Any
) -> Tuple[bool, str]:
    if state is None and record.get("operation") not in {"DELETE", "REDACT"}:
        return False, "G2.4 Fail: Null State permitted only for DELETE/REDACT"
    try:
        computed_hash = compute_state_hash(state, record)
    except Exception as exc:
        return False, f"G2.1 Fail: Canonicalisation error: {exc}"
    if record.get("newState") != computed_hash:
        return False, "G2.2 Fail: Hash mismatch"
    return True, "PASS"


def _is_auto_schema(schema: Mapping[str, Any], version: object) -> bool:
    schema_id = schema.get("$id")
    schema_version = schema.get("version")
    return (
        isinstance(version, str)
        and isinstance(schema_id, str)
        and schema_id == version == schema_version
        and version.startswith("auto/")
    )


def _coerce_integer(value: str) -> Any:
    if not REGEX_INTEGER_STRING.fullmatch(value):
        return value
    try:
        parsed = int(value, 10)
    except ValueError:
        return value
    return parsed if INT64_MIN <= parsed <= INT64_MAX else value


def _coerce_number(value: str) -> Any:
    if not REGEX_NUMBER_STRING.fullmatch(value):
        return value
    try:
        decimal_value = Decimal(value)
        parsed = float(value)
    except (InvalidOperation, ValueError, OverflowError):
        return value
    if not math.isfinite(parsed) or decimal_value != Decimal.from_float(parsed):
        return value
    return parsed


def _coerce_value(value: Any, definition: Mapping[str, Any]) -> Any:
    expected_type = definition.get("type")
    coerced = value
    if expected_type == "boolean" and isinstance(value, str):
        if value == "true":
            coerced = True
        elif value == "false":
            coerced = False
    elif expected_type == "null" and value == "null":
        coerced = None
    elif expected_type == "integer" and isinstance(value, str):
        coerced = _coerce_integer(value)
    elif expected_type == "number" and isinstance(value, str):
        coerced = _coerce_number(value)
    elif expected_type == "timestamp" and isinstance(value, str):
        try:
            coerced = normalize_timestamp(value)
        except ValueError:
            pass
    elif expected_type == "object" and isinstance(value, dict):
        fields = definition.get("fields", {})
        coerced = {
            key: _coerce_value(item, fields[key]) if key in fields else item
            for key, item in value.items()
        }
    elif expected_type == "array" and isinstance(value, list):
        alternatives = definition.get("items", [])
        if len(alternatives) == 1:
            coerced = [_coerce_value(item, alternatives[0]) for item in value]
    return coerced


def prepare_state_for_validation(state: Any, schema: Mapping[str, Any]) -> Any:
    """Apply only the closed MOPS-Lite coercion table to an auto schema."""
    prepared = copy.deepcopy(state)
    if prepared is None or not isinstance(schema, Mapping):
        return prepared
    if not _is_auto_schema(schema, schema.get("version")):
        return prepared
    if not isinstance(prepared, dict):
        return prepared
    fields = schema.get("fields", {})
    return {
        key: (
            _coerce_value(value, fields[key])
            if key != "extensions" and key in fields
            else value
        )
        for key, value in prepared.items()
    }


def _constraint_structure_error(constraints: Any, path: str) -> Optional[str]:
    if constraints is None:
        return None
    if not isinstance(constraints, list):
        return f"ConstraintSet must be an array at '{path}'"
    for index, constraint in enumerate(constraints):
        cpath = f"{path}.constraints[{index}]"
        if not isinstance(constraint, Mapping):
            return f"Constraint must be an object at '{cpath}'"
        if set(constraint) - {"rule", "value"}:
            return f"Unknown constraint member at '{cpath}'"
        rule = constraint.get("rule")
        if not isinstance(rule, str) or not rule:
            return f"Constraint rule must be a non-empty string at '{cpath}'"
        if rule not in SUPPORTED_CONSTRAINT_RULES:
            return f"Unsupported constraint rule '{rule}' at '{cpath}'"
        if rule != "non_negative" and "value" not in constraint:
            return f"Constraint '{rule}' requires value at '{cpath}'"
        expected = constraint.get("value")
        if rule in {"min", "minimum", "max", "maximum"}:
            if not isinstance(expected, (int, float)) or isinstance(expected, bool):
                return f"Constraint '{rule}' requires a numeric threshold at '{cpath}'"
            if isinstance(expected, float) and not math.isfinite(expected):
                return f"Constraint '{rule}' threshold must be finite at '{cpath}'"
        elif rule == "regex":
            if not isinstance(expected, str):
                return f"Constraint 'regex' requires a string pattern at '{cpath}'"
            try:
                re.compile(expected)
            except re.error:
                return f"Constraint 'regex' has invalid pattern at '{cpath}'"
        elif rule in {"allowed_values", "enum"} and not isinstance(expected, list):
            return f"Constraint '{rule}' requires a list at '{cpath}'"
        elif rule in {"min_length", "max_length"}:
            if not isinstance(expected, int) or isinstance(expected, bool) or expected < 0:
                return f"Constraint '{rule}' requires a non-negative integer at '{cpath}'"
        elif rule in {"required_fields", "forbid_fields", "exactly_one_of"}:
            if not isinstance(expected, list) or not all(
                isinstance(item, str) for item in expected
            ):
                return f"Constraint '{rule}' requires a string list at '{cpath}'"
    return None


def _constraint_error(
    value: Any, constraint: Mapping[str, Any], path: str
) -> Optional[str]:
    rule = constraint["rule"]
    expected = constraint.get("value")
    if rule in {"min", "minimum"}:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return f"Constraint '{rule}' requires numeric value at '{path}'"
        return None if value >= expected else f"Minimum violated at '{path}'"
    if rule in {"max", "maximum"}:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return f"Constraint '{rule}' requires numeric value at '{path}'"
        return None if value <= expected else f"Maximum violated at '{path}'"
    if rule == "non_negative":
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return f"Constraint 'non_negative' requires numeric value at '{path}'"
        return None if value >= 0 else f"Non-negative constraint violated at '{path}'"
    if rule == "regex":
        if not isinstance(value, str):
            return f"Constraint 'regex' requires string value at '{path}'"
        return None if re.fullmatch(expected, value) else f"Regex violated at '{path}'"
    if rule in {"allowed_values", "enum"}:
        return None if value in expected else f"Allowed-values constraint violated at '{path}'"
    if rule in {"min_length", "max_length"}:
        if not isinstance(value, (str, list, dict)):
            return f"Constraint '{rule}' requires sized value at '{path}'"
        if rule == "min_length":
            return None if len(value) >= expected else f"Minimum length violated at '{path}'"
        return None if len(value) <= expected else f"Maximum length violated at '{path}'"
    if rule in {"required_fields", "forbid_fields", "exactly_one_of"}:
        if not isinstance(value, dict):
            return f"Constraint '{rule}' requires an object at '{path}'"
        present = [field for field in expected if field in value]
        if rule == "required_fields":
            return None if len(present) == len(expected) else f"Required-fields constraint violated at '{path}'"
        if rule == "forbid_fields":
            return None if not present else f"Forbidden-fields constraint violated at '{path}'"
        return None if len(present) == 1 else f"Exactly-one-of constraint violated at '{path}'"
    return f"Unsupported constraint rule '{rule}' at '{path}'"


def _validate_constraints(value: Any, constraints: Any, path: str) -> Optional[str]:
    structure_error = _constraint_structure_error(constraints, path)
    if structure_error:
        return structure_error
    for constraint in constraints or []:
        error = _constraint_error(value, constraint, path)
        if error:
            return error
    return None


def _validate_value(value: Any, definition: Mapping[str, Any], path: str) -> Optional[str]:
    expected_type = definition.get("type")
    if expected_type == "unknown":
        type_error = None
    elif expected_type == "null":
        type_error = None if value is None else f"Type mismatch for '{path}'"
    elif expected_type == "string":
        type_error = None if isinstance(value, str) else f"Type mismatch for '{path}'"
    elif expected_type == "timestamp":
        type_error = None if is_canonical_timestamp(value) else f"Type mismatch for '{path}'"
    elif expected_type == "boolean":
        type_error = None if isinstance(value, bool) else f"Type mismatch for '{path}'"
    elif expected_type == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            type_error = f"Type mismatch for '{path}'"
        elif not INT64_MIN <= value <= INT64_MAX:
            type_error = f"Integer out of bounds at '{path}'"
        else:
            type_error = None
    elif expected_type == "number":
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            type_error = f"Type mismatch for '{path}'"
        elif isinstance(value, float) and not math.isfinite(value):
            type_error = f"Number is not finite at '{path}'"
        else:
            type_error = None
    elif expected_type == "object":
        if not isinstance(value, dict):
            type_error = f"Type mismatch for '{path}'"
        else:
            nested_fields = definition.get("fields", {})
            for field_name, field_def in nested_fields.items():
                if field_def.get("required", False) and field_name not in value:
                    return f"Missing required field '{path}.{field_name}'"
            for key, item in value.items():
                if key not in nested_fields:
                    return f"Undeclared field '{path}.{key}'"
                error = _validate_value(item, nested_fields[key], f"{path}.{key}")
                if error:
                    return error
            type_error = None
    elif expected_type == "array":
        if not isinstance(value, list):
            type_error = f"Type mismatch for '{path}'"
        else:
            alternatives = definition.get("items", [])
            for index, item in enumerate(value):
                if alternatives and all(
                    _validate_value(item, option, f"{path}[{index}]") is not None
                    for option in alternatives
                ):
                    return f"No permitted array item type at '{path}[{index}]'"
            type_error = None
    else:
        return f"Unsupported schema type '{expected_type}' at '{path}'"
    if type_error:
        return type_error
    return _validate_constraints(value, definition.get("constraints"), path)


def _field_definition_error(definition: Any, path: str) -> Optional[str]:
    if not isinstance(definition, Mapping):
        return f"FieldDefinition must be an object at '{path}'"
    allowed = {
        "type",
        "required",
        "default",
        "constraints",
        "fields",
        "items",
        "description",
    }
    unexpected = set(definition) - allowed
    if unexpected:
        return f"Unknown FieldDefinition members {sorted(unexpected)} at '{path}'"
    expected_type = definition.get("type")
    if expected_type not in SCHEMA_TYPES:
        return f"Invalid field type '{expected_type}' at '{path}'"
    if "required" in definition and not isinstance(definition["required"], bool):
        return f"required must be Boolean at '{path}'"
    if "description" in definition and not isinstance(definition["description"], str):
        return f"description must be a string at '{path}'"

    if expected_type == "object":
        fields = definition.get("fields", {})
        if not isinstance(fields, Mapping):
            return f"fields must be an object at '{path}'"
        for name, nested in fields.items():
            if not isinstance(name, str):
                return f"Field name must be a string at '{path}'"
            error = _field_definition_error(nested, f"{path}.{name}")
            if error:
                return error
    elif "fields" in definition:
        return f"fields is valid only for object type at '{path}'"

    if expected_type == "array":
        items = definition.get("items", [])
        if not isinstance(items, list):
            return f"items must be an array at '{path}'"
        for index, item in enumerate(items):
            error = _field_definition_error(item, f"{path}.items[{index}]")
            if error:
                return error
    elif "items" in definition:
        return f"items is valid only for array type at '{path}'"

    constraint_error = _constraint_structure_error(definition.get("constraints"), path)
    if constraint_error:
        return constraint_error
    if "default" in definition:
        error = _validate_value(definition["default"], definition, f"{path}.default")
        if error:
            return f"Default does not conform: {error}"
    return None


def _schema_definition_error(schema: Any) -> Optional[str]:
    if not isinstance(schema, Mapping):
        return "SchemaDef must be an object"
    allowed = {"$id", "version", "fields", "constraints", "description"}
    unexpected = set(schema) - allowed
    if unexpected:
        return f"Unknown SchemaDef members {sorted(unexpected)}"
    schema_id = schema.get("$id")
    version = schema.get("version")
    fields = schema.get("fields")
    if not isinstance(schema_id, str) or not schema_id or any(
        char.isspace() for char in schema_id
    ):
        return "SchemaDef.$id must be a non-empty URI/reference string"
    if not is_valid_schema_version(version):
        return "SchemaDef.version is invalid"
    if not isinstance(fields, Mapping):
        return "SchemaDef.fields must be an object"
    if "description" in schema and not isinstance(schema["description"], str):
        return "SchemaDef.description must be a string"
    if schema_id.startswith("auto/") or str(version).startswith("auto/"):
        if schema_id != version:
            return "Auto SchemaDef.$id must exactly equal its auto schemaVersion"
    if "extensions" in fields:
        return "Baseline SchemaDef must not define extensions"
    for name, definition in fields.items():
        if not isinstance(name, str):
            return "SchemaDef field names must be strings"
        error = _field_definition_error(definition, name)
        if error:
            return error
    return _constraint_structure_error(schema.get("constraints"), "$")


def gate_3_schema_correctness(
    record: Mapping[str, Any], state: Any, schema: Mapping[str, Any]
) -> Tuple[bool, str]:
    schema_error = _schema_definition_error(schema)
    if schema_error:
        return False, f"G3.1 Fail: {schema_error}"
    if record.get("schemaVersion") != schema.get("version"):
        return False, "G3.8 Fail: Version mismatch"
    if state is None:
        return True, "PASS (Tombstone)"
    if not isinstance(state, dict):
        return False, "G3.1 Fail: Candidate State must be an object"
    if "extensions" in state and not isinstance(state["extensions"], dict):
        return False, "G3.9 Fail: extensions must be a JSON object"

    core_state = {key: value for key, value in state.items() if key != "extensions"}
    schema_fields = schema["fields"]
    is_auto_schema = _is_auto_schema(schema, record.get("schemaVersion"))
    for field_name, field_def in schema_fields.items():
        if field_def.get("required", False) and field_name not in core_state:
            return False, f"G3.2 Fail: Missing required field '{field_name}'"
    for key, value in core_state.items():
        if key not in schema_fields:
            if is_auto_schema:
                continue
            return False, f"G3.5 Fail: Undeclared field '{key}'"
        error = _validate_value(value, schema_fields[key], key)
        if error:
            return False, f"G3.3 Fail: {error}"
    constraint_error = _validate_constraints(
        core_state, schema.get("constraints"), "$"
    )
    if constraint_error:
        return False, f"G3.6 Fail: {constraint_error}"
    return True, "PASS"


def gate_4_operational_safety(
    record: Mapping[str, Any],
    state: Any,
    prior_record: Optional[Mapping[str, Any]] = None,
) -> Tuple[bool, str]:
    operation = record.get("operation")
    agent = record.get("agent")
    if not isinstance(agent, str) or not agent.strip():
        return False, "G4.1 Fail: Agent identity empty"
    if operation == "DELETE" and not (
        state is None or record.get("policyContext") is not None
    ):
        return False, "G4.2 Fail: DELETE requires tombstone or policyContext"
    if operation == "REDACT" and record.get("policyContext") is None:
        return False, "G4.3 Fail: REDACT requires policyContext"
    if operation == "UPDATE":
        if prior_record is None:
            return False, "G4.5 Fail: UPDATE MUST NOT create a Memory Object"
        if record.get("newState") == prior_record.get("newState"):
            return False, "G4.4 Fail: Zero-change UPDATE prohibited"
    return True, "PASS"


def validate_candidate(
    record: Mapping[str, Any],
    state: Any,
    schema: Mapping[str, Any],
    prior_record: Optional[Mapping[str, Any]] = None,
    *,
    state_is_prepared: bool = False,
) -> ValidationResult:
    """Run Gates 1-4 sequentially and stop before invoking any later gate."""
    prepared_state = (
        copy.deepcopy(state)
        if state_is_prepared
        else prepare_state_for_validation(state, schema)
    )
    gate_results: Dict[str, str] = {}
    gates: Sequence[Tuple[int, str, Callable[[], Tuple[bool, str]]]] = (
        (1, "gate_1", lambda: gate_1_structural_integrity(record, prior_record)),
        (2, "gate_2", lambda: gate_2_cryptographic_verification(record, prepared_state)),
        (3, "gate_3", lambda: gate_3_schema_correctness(record, prepared_state, schema)),
        (4, "gate_4", lambda: gate_4_operational_safety(record, prepared_state, prior_record)),
    )
    for gate_number, gate_name, invoke in gates:
        passed, message = invoke()
        gate_results[gate_name] = message
        if not passed:
            return ValidationResult(
                ok=False,
                failed_gate=gate_number,
                message=message,
                state=prepared_state,
                gate_results=gate_results,
            )
    return ValidationResult(
        ok=True,
        failed_gate=None,
        message="PASS",
        state=prepared_state,
        gate_results=gate_results,
    )


def validate_vector(vector: Mapping[str, Any]) -> bool:
    inputs = vector["inputs"]
    record = inputs["candidate_record"]
    state = inputs["candidate_state"]
    schema = inputs["schema_def"]
    prior = inputs.get("prior_record")
    expected = vector["gates_expected"]
    prepared = prepare_state_for_validation(state, schema)
    gate_calls: Sequence[Tuple[str, Callable[[], Tuple[bool, str]]]] = (
        ("gate_1_syntax", lambda: gate_1_structural_integrity(record, prior)),
        ("gate_2_integrity", lambda: gate_2_cryptographic_verification(record, prepared)),
        ("gate_3_schema", lambda: gate_3_schema_correctness(record, prepared, schema)),
        ("gate_4_protocol", lambda: gate_4_operational_safety(record, prepared, prior)),
    )
    for expected_name, invoke in gate_calls:
        expected_result = expected.get(expected_name)
        if expected_result == "N/A":
            return True
        result, _ = invoke()
        if result != expected_result:
            return False
        if result is False:
            return True
    return True


if __name__ == "__main__":
    try:
        with open("17-K-compliance-vectors.json", "r", encoding="utf-8") as handle:
            suite = json.load(handle)
    except FileNotFoundError:
        sys.exit(1)
    sys.exit(0 if all(validate_vector(vector) for vector in suite["vectors"]) else 1)
