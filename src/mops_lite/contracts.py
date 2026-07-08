from __future__ import annotations

import re

_EXPLICIT_SCHEMA_VERSION = re.compile(
    r"^[0-9]+\.[0-9]+(?:\.[0-9]+)?(?:-[0-9A-Za-z]+(?:[.-][0-9A-Za-z]+)*)?$"
)
_AUTO_SCHEMA_VERSION = re.compile(
    r"^auto/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*/"
    r"[A-Za-z0-9_.:-]+/v[1-9][0-9]*$"
)


def is_valid_schema_version(value: object) -> bool:
    """Return whether value matches one frozen MOPS-Lite v1 form."""
    if not isinstance(value, str):
        return False
    return bool(
        _EXPLICIT_SCHEMA_VERSION.fullmatch(value)
        or _AUTO_SCHEMA_VERSION.fullmatch(value)
    )


def validate_schema_version(value: object) -> str:
    """Return a valid schemaVersion or raise ValueError."""
    if not is_valid_schema_version(value):
        raise ValueError(
            "schemaVersion must be an explicit version token such as '1.0' "
            "or an auto schema reference such as 'auto/personal/item/v1'"
        )
    return value
