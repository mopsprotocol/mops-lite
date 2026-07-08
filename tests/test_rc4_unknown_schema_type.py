from mops_lite import reference_validator as validator


def test_unknown_schema_type_rejected_after_package_hardening() -> None:
    assert "unknown" not in validator.SCHEMA_TYPES

    passed, message = validator.gate_3_schema_correctness(
        {"schemaVersion": "1.0"},
        {"value": "anything"},
        {
            "$id": "test-schema",
            "version": "1.0",
            "fields": {
                "value": {"type": "unknown", "required": True},
            },
        },
    )

    assert not passed
    assert "Invalid field type 'unknown'" in message
