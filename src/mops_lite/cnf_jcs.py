from __future__ import annotations

import json
import math
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Any, List, Tuple


class CNFError(ValueError):
    """Raised when input cannot be canonicalised under the MOPS CNF rules."""


INT64_MIN = -(2**63)
INT64_MAX = 2**63 - 1
_MAX_DEPTH = 500
_ESCAPE = re.compile(r'[\x00-\x1f\\"\b\f\n\r\t]')
_ESCAPE_MAP = {
    "\\": "\\\\",
    '"': '\\"',
    "\b": "\\b",
    "\f": "\\f",
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
}
for _codepoint in range(0x20):
    _ESCAPE_MAP.setdefault(chr(_codepoint), f"\\u{_codepoint:04x}")


def _validate_scalars(value: str) -> None:
    for char in value:
        if 0xD800 <= ord(char) <= 0xDFFF:
            raise CNFError(
                f"Invalid Unicode scalar value detected: U+{ord(char):04X}"
            )


def _validate_int64(raw_token: str) -> int:
    try:
        value = int(raw_token, 10)
    except ValueError as exc:
        raise CNFError(f"Invalid integer token: {raw_token}") from exc
    if not INT64_MIN <= value <= INT64_MAX:
        raise CNFError(f"Integer {value} exceeds signed 64-bit bounds")
    return value


def _validate_float_lossless(raw_token: str) -> float:
    try:
        decimal_token = Decimal(raw_token)
        value = float(raw_token)
    except (InvalidOperation, ValueError, OverflowError) as exc:
        raise CNFError(f"Invalid numeric token: {raw_token}") from exc
    if not math.isfinite(value):
        raise CNFError(f"Non-finite number rejected: {raw_token}")
    if decimal_token != Decimal.from_float(value):
        raise CNFError(f"Non-lossless number rejected (binary64 rounding): {raw_token}")
    return value


def _reject_parse_constant(constant: str) -> None:
    raise CNFError(f"Non-finite number constant rejected: {constant}")


def _duplicate_key_check_hook(pairs: List[Tuple[Any, Any]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise CNFError(f"Duplicate JSON member name detected: '{key}'")
        result[key] = value
    return result


def _prepare(value: Any, depth: int = 0) -> Any:
    """Validate the MOPS numeric floor and apply NFC before JCS serialization."""
    if depth > _MAX_DEPTH:
        raise CNFError("Payload exceeds maximum recursion depth")

    if isinstance(value, str):
        _validate_scalars(value)
        return unicodedata.normalize("NFC", value)

    if isinstance(value, dict):
        normalised = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise CNFError(
                    f"Dictionary keys must be strings. Found: {type(key).__name__}"
                )
            _validate_scalars(key)
            normalised_key = unicodedata.normalize("NFC", key)
            if normalised_key in normalised:
                raise CNFError(
                    f"NFC key collision: '{key}' collides with an existing key"
                )
            normalised[normalised_key] = _prepare(item, depth + 1)
        return normalised

    if isinstance(value, list):
        return [_prepare(item, depth + 1) for item in value]

    if isinstance(value, bool) or value is None:
        return value

    if isinstance(value, int):
        if not INT64_MIN <= value <= INT64_MAX:
            raise CNFError(f"Integer {value} exceeds signed 64-bit bounds")
        return value

    if isinstance(value, float):
        if not math.isfinite(value):
            raise CNFError("NaN/Infinity not permitted in MOPS state")
        return value

    raise CNFError(f"Unsupported value type: {type(value).__name__}")


def _serialize_string(value: str, sink: BytesIO) -> None:
    def replace(match: re.Match[str]) -> str:
        return _ESCAPE_MAP[match.group(0)]

    sink.write(b'"')
    try:
        sink.write(_ESCAPE.sub(replace, value).encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise CNFError("Input contains non-UTF-8 codepoints") from exc
    sink.write(b'"')


def _serialize_float(value: float, sink: BytesIO) -> None:
    """Serialize binary64 using ECMA-262/JCS shortest-number formatting.

    This routine is adapted from Trail of Bits' Apache-2.0 licensed rfc8785.py,
    itself based on Andrew Rundgren's RFC 8785 reference implementation.
    """
    if not math.isfinite(value):
        raise CNFError(f"{value} is not representable in JCS")
    if value == 0:
        sink.write(b"0")
        return
    if value < 0:
        sink.write(b"-")
        _serialize_float(-value, sink)
        return

    stringified = str(value)
    exponent = ""
    exponent_value = 0
    marker = stringified.find("e")
    if marker > 0:
        exponent = stringified[marker:]
        if exponent[2:3] == "0":
            exponent = exponent[:2] + exponent[3:]
        stringified = stringified[:marker]
        exponent_value = int(exponent[1:])

    first = stringified
    dot = ""
    last = ""
    marker = stringified.find(".")
    if marker > 0:
        dot = "."
        first = stringified[:marker]
        last = stringified[marker + 1 :]

    if last == "0":
        dot = ""
        last = ""

    if 0 < exponent_value < 21:
        first += last
        last = ""
        dot = ""
        exponent = ""
        zeros = exponent_value - len(first)
        while zeros >= 0:
            zeros -= 1
            first += "0"
    elif -7 < exponent_value < 0:
        last = first + last
        first = "0"
        dot = "."
        exponent = ""
        zeros = exponent_value
        while zeros < -1:
            zeros += 1
            last = "0" + last

    sink.write(f"{first}{dot}{last}{exponent}".encode("ascii"))


def _serialize(value: Any, sink: BytesIO) -> None:
    if value is None:
        sink.write(b"null")
    elif isinstance(value, bool):
        sink.write(b"true" if value else b"false")
    elif isinstance(value, int):
        sink.write(str(value).encode("ascii"))
    elif isinstance(value, float):
        _serialize_float(value, sink)
    elif isinstance(value, str):
        _serialize_string(value, sink)
    elif isinstance(value, list):
        sink.write(b"[")
        for index, item in enumerate(value):
            if index:
                sink.write(b",")
            _serialize(item, sink)
        sink.write(b"]")
    elif isinstance(value, dict):
        try:
            ordered = sorted(
                value.items(), key=lambda pair: pair[0].encode("utf-16be")
            )
        except (AttributeError, UnicodeEncodeError) as exc:
            raise CNFError("Object keys must be valid Unicode strings") from exc
        sink.write(b"{")
        for index, (key, item) in enumerate(ordered):
            if index:
                sink.write(b",")
            _serialize_string(key, sink)
            sink.write(b":")
            _serialize(item, sink)
        sink.write(b"}")
    else:
        raise CNFError(f"Unsupported value type: {type(value).__name__}")


def canonicalize(value: Any) -> str:
    """Return NFC-normalised RFC 8785 canonical JSON with MOPS numeric bounds."""
    try:
        prepared = _prepare(value)
        sink = BytesIO()
        _serialize(prepared, sink)
        return sink.getvalue().decode("utf-8")
    except CNFError:
        raise
    except Exception as exc:
        raise CNFError(f"Canonicalisation failed: {exc}") from exc


def canonicalize_json(json_text: str) -> str:
    """Parse strict JSON, enforce MOPS admission rules, and return canonical JSON."""
    try:
        parsed = json.loads(
            json_text,
            object_pairs_hook=_duplicate_key_check_hook,
            parse_float=_validate_float_lossless,
            parse_int=_validate_int64,
            parse_constant=_reject_parse_constant,
        )
        return canonicalize(parsed)
    except json.JSONDecodeError as exc:
        raise CNFError(f"Invalid JSON: {exc}") from exc
    except CNFError:
        raise
    except Exception as exc:
        raise CNFError(f"Strict canonicalisation failed: {exc}") from exc
