from __future__ import annotations

import re
from datetime import datetime

_TIMESTAMP_INPUT = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,3}))?Z$"
)
_TIMESTAMP_CANONICAL = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$"
)


def normalize_timestamp(value: str) -> str:
    """Validate one UTC instant and return canonical millisecond precision."""
    if not isinstance(value, str):
        raise ValueError("timestamp must be a string")
    match = _TIMESTAMP_INPUT.fullmatch(value)
    if not match:
        raise ValueError(
            "timestamp must use UTC Z and YYYY-MM-DDTHH:mm:ss[.sss]Z"
        )
    year, month, day, hour, minute, second = map(int, match.groups()[:6])
    fraction = match.group(7) or ""
    milliseconds = fraction.ljust(3, "0") if fraction else "000"
    try:
        datetime(year, month, day, hour, minute, second)
    except ValueError as exc:
        raise ValueError(f"invalid timestamp instant: {value}") from exc
    return (
        f"{year:04d}-{month:02d}-{day:02d}T"
        f"{hour:02d}:{minute:02d}:{second:02d}.{milliseconds}Z"
    )


def is_canonical_timestamp(value: object) -> bool:
    if not isinstance(value, str) or not _TIMESTAMP_CANONICAL.fullmatch(value):
        return False
    try:
        return normalize_timestamp(value) == value
    except ValueError:
        return False
