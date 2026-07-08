import pytest

from mops_lite.contracts import is_valid_schema_version, validate_schema_version


@pytest.mark.parametrize(
    "value",
    [
        "1.0",
        "1.2.3",
        "1.0-beta",
        "auto/personal/current_mood/v1",
        "auto/personal/habits/item:1/v12",
    ],
)
def test_schema_version_accepts_frozen_forms(value):
    assert is_valid_schema_version(value)
    assert validate_schema_version(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "1",
        "v1",
        "auto/preview_v1",
        "auto/personal/current mood/v1",
        "auto/personal/item/v0",
        "",
        None,
    ],
)
def test_schema_version_rejects_ambiguous_or_legacy_forms(value):
    assert not is_valid_schema_version(value)
    with pytest.raises(ValueError):
        validate_schema_version(value)
