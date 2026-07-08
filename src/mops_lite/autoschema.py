from __future__ import annotations

from typing import Any, Dict

Schema = Dict[str, Any]


def _type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "unknown"


def _preview_type_name(value: Any) -> str:
    mapping = {"boolean": "bool", "integer": "int", "number": "float"}
    return mapping.get(_type_name(value), _type_name(value))


def infer_schema(payload: Any, *, max_depth: int = 6) -> Schema:
    """Return a bounded, non-normative developer preview."""

    def walk(value: Any, depth: int) -> Any:
        value_type = _preview_type_name(value)
        if depth >= max_depth:
            return {"type": value_type}
        if value_type == "object":
            properties = {
                str(key): walk(item, depth + 1)
                for key, item in value.items()
            }
            return {
                "type": "object",
                "properties": dict(sorted(properties.items())),
            }
        if value_type == "array":
            items = [walk(item, depth + 1) for item in value[:16]]
            unique_items = []
            for item in items:
                if item not in unique_items:
                    unique_items.append(item)
            return {
                "type": "array",
                "items": unique_items or [{"type": "unknown"}],
            }
        return {"type": value_type}

    return {"schema": "auto_preview_v1", "root": walk(payload, 0)}


def infer_schema_def(
    payload: Any,
    *,
    schema_id: str,
    version: str,
    max_depth: int = 12,
) -> Schema:
    """Infer the complete deterministic core SchemaDef used by Gate 3."""
    if not isinstance(payload, dict):
        raise ValueError("MOPS-Lite candidate State must be a JSON object")

    def field_def(value: Any, depth: int) -> Schema:
        value_type = _type_name(value)
        definition: Schema = {"type": value_type, "required": True}
        if depth >= max_depth:
            return definition
        if value_type == "object":
            definition["fields"] = {
                str(key): field_def(item, depth + 1)
                for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
            }
        elif value_type == "array":
            item_defs = []
            for item in value:
                inferred = field_def(item, depth + 1)
                inferred.pop("required", None)
                if inferred not in item_defs:
                    item_defs.append(inferred)
            definition["items"] = item_defs or [{"type": "unknown"}]
        return definition

    return {
        "$id": schema_id,
        "version": version,
        "fields": {
            str(key): field_def(value, 1)
            for key, value in sorted(payload.items(), key=lambda pair: str(pair[0]))
            if key != "extensions"
        },
    }
