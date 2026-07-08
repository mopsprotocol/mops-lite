from __future__ import annotations

import re
from typing import Any, Dict, Mapping

from .contracts import is_valid_schema_version
from .reference_validator import ValidationError
from .stores.base import StorageConflictError
from .timestamps import is_canonical_timestamp

_NAMESPACE = re.compile(r"^[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*$")
_BASE_MEMBERS = {"mop_version", "namespace", "operation", "context"}
_OPERATION_MEMBERS = {
    "COMMIT": {"schemaVersion", "payload", "policyContext", "provenance"},
    "UPDATE": {"schemaVersion", "payload", "policyContext", "provenance"},
    "QUERY": {"targetSchemaVersion"},
    "RENDER": {"templateId", "templateVersion"},
    "HISTORY": set(),
    "DELETE": {"schemaVersion", "policyContext", "provenance"},
    "REDACT": {"schemaVersion", "policyContext", "provenance"},
}
_REQUIRED_MEMBERS = {
    "COMMIT": {"schemaVersion", "payload"},
    "UPDATE": {"payload"},
    "QUERY": set(),
    "RENDER": {"templateId", "templateVersion"},
    "HISTORY": set(),
    "DELETE": {"policyContext"},
    "REDACT": {"policyContext"},
}


class RequestValidationError(ValueError):
    """Raised internally for deterministic closed-request rejection."""


class StatePreconditionError(RuntimeError):
    """Raised when a valid operation conflicts with the authoritative State."""


def validate_request(request: Mapping[str, Any]) -> Dict[str, Any]:
    if not isinstance(request, Mapping):
        raise RequestValidationError("Request must be an object")

    operation = request.get("operation")
    if operation not in _OPERATION_MEMBERS:
        raise RequestValidationError("operation is missing or invalid")
    if request.get("mop_version") != "1.0":
        raise RequestValidationError("mop_version must equal '1.0'")

    keys = set(request)
    if not _BASE_MEMBERS <= keys:
        raise RequestValidationError("Request is missing required base members")
    allowed = _BASE_MEMBERS | _OPERATION_MEMBERS[operation]
    if keys - allowed:
        raise RequestValidationError("Request contains an unknown or ineligible member")
    if not _REQUIRED_MEMBERS[operation] <= keys:
        raise RequestValidationError("Request is missing an operation-required member")

    namespace = request.get("namespace")
    if not isinstance(namespace, str) or not _NAMESPACE.fullmatch(namespace):
        raise RequestValidationError("namespace is invalid")

    context = request.get("context")
    if not isinstance(context, Mapping) or set(context) != {"agent_id", "timestamp"}:
        raise RequestValidationError("context must contain exactly agent_id and timestamp")
    if not isinstance(context.get("agent_id"), str) or not context["agent_id"].strip():
        raise RequestValidationError("context.agent_id must be a non-empty string")
    if not is_canonical_timestamp(context.get("timestamp")):
        raise RequestValidationError("context.timestamp must be canonical .sssZ UTC")

    if "schemaVersion" in request and not is_valid_schema_version(request["schemaVersion"]):
        raise RequestValidationError("schemaVersion is invalid")
    if "targetSchemaVersion" in request and not is_valid_schema_version(request["targetSchemaVersion"]):
        raise RequestValidationError("targetSchemaVersion is invalid")
    if operation in {"COMMIT", "UPDATE"} and not isinstance(request.get("payload"), dict):
        raise RequestValidationError("payload must be an object")
    if operation in {"DELETE", "REDACT"} and not isinstance(request.get("policyContext"), dict):
        raise RequestValidationError("policyContext must be an object")
    for member in ("policyContext", "provenance"):
        if member in request and not isinstance(request[member], dict):
            raise RequestValidationError(f"{member} must be an object")
    if operation == "RENDER":
        for member in ("templateId", "templateVersion"):
            if not isinstance(request.get(member), str) or not request[member].strip():
                raise RequestValidationError(f"{member} must be a non-empty string")

    return dict(request)


def error_response(exc: Exception) -> Dict[str, Any]:
    status = "ERROR"
    error_class = "ExecutionError"
    message = str(exc) or exc.__class__.__name__

    if isinstance(exc, RequestValidationError):
        status, error_class = "INVALID", "GrammarError"
    elif isinstance(exc, ValidationError):
        gate = exc.result.failed_gate
        detail = exc.result.message
        message = detail
        if gate == 1:
            status, error_class = "INVALID", "GrammarError"
        elif gate == 2:
            status, error_class = "CONFLICT", "StateConflictError"
        elif gate == 3:
            status, error_class = "INVALID", "SchemaError"
        elif gate == 4 and "requires an existing Memory Object" in detail:
            status, error_class = "INVALID", "NamespaceError"
        elif gate == 4 and "G4.4 Fail" in detail:
            status, error_class = "CONFLICT", "StateConflictError"
        elif gate == 4 and "policyContext" in detail:
            status, error_class = "UNAUTHORISED", "PolicyError"
    elif isinstance(exc, (StatePreconditionError, StorageConflictError)):
        status, error_class = "CONFLICT", "StateConflictError"
    elif isinstance(exc, ValueError):
        status = "INVALID"
        lowered = message.lower()
        if "namespace" in lowered or "existing memory object" in lowered:
            error_class = "NamespaceError"
        elif "schema" in lowered or "version" in lowered:
            error_class = "SchemaError"
        else:
            error_class = "GrammarError"

    return {"status": status, "error": {"class": error_class, "message": message}}
