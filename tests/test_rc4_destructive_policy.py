import mops_lite.reference_validator as validator


def test_delete_and_redact_require_object_policy_context():
    prior = {"newState": "sha256:" + "1" * 64}

    for operation in ("DELETE", "REDACT"):
        record = {
            "operation": operation,
            "policyContext": "not-an-object",
        }
        passed, message = validator.gate_4_operational_safety(record, None, prior)
        assert not passed
        assert "Object-valued policyContext" in message
