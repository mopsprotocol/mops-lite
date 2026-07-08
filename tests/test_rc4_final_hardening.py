from __future__ import annotations

import json
from pathlib import Path

from mops_lite.reference_validator import validate_vector


def test_destructive_mutations_require_existing_object() -> None:
    fixture = Path(__file__).parent / "fixtures" / "17-K-existing-object-vectors.json"
    suite = json.loads(fixture.read_text(encoding="utf-8"))
    assert all(validate_vector(vector) for vector in suite["vectors"])


def test_auto_schema_rejects_undeclared_persisted_fields() -> None:
    vector = {
        "id": "AUTO-CLOSED",
        "gates_expected": {
            "gate_1_syntax": True,
            "gate_2_integrity": True,
            "gate_3_schema": False,
            "gate_4_protocol": "N/A",
        },
        "inputs": {
            "schema_def": {
                "$id": "auto/personal/mood/current/v1",
                "version": "auto/personal/mood/current/v1",
                "fields": {"mood": {"type": "string", "required": True}},
            },
            "candidate_record": {
                "namespace": "personal/mood",
                "operation": "COMMIT",
                "schemaVersion": "auto/personal/mood/current/v1",
                "agent": "lite_agent",
                "timestamp": "2026-01-01T12:00:00.000Z",
                "oldState": None,
                "newState": "sha256:20b1791f597cc763677b99c2ce95bd76bcf90282130036cdf0314ecc71b6f226",
            },
            "candidate_state": {
                "mood": "happy",
                "extra_field": "allowed_in_lite",
            },
            "prior_record": None,
        },
    }
    assert validate_vector(vector)
