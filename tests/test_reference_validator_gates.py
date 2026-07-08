import json
from pathlib import Path

from mops_lite.reference_validator import (
    gate_1_structural_integrity,
    gate_2_cryptographic_verification,
    gate_3_schema_correctness,
    gate_4_operational_safety,
)


FIXTURE = Path(__file__).parent / "fixtures" / "17-K-compliance-vectors.json"


def load_vectors():
    with FIXTURE.open("r", encoding="utf-8") as f:
        return json.load(f)["vectors"]


def test_reference_validator_vectors_match_expected_gate_results():
    for vector in load_vectors():
        inputs = vector["inputs"]
        expected = vector["gates_expected"]

        record = inputs["candidate_record"]
        state = inputs["candidate_state"]
        schema = inputs["schema_def"]
        prior = inputs.get("prior_record")

        g1, _ = gate_1_structural_integrity(record, prior)
        assert g1 is expected["gate_1_syntax"], vector["id"]

        if expected["gate_2_integrity"] == "N/A":
            continue

        g2, _ = gate_2_cryptographic_verification(record, state)
        assert g2 is expected["gate_2_integrity"], vector["id"]

        if expected["gate_3_schema"] == "N/A":
            continue

        g3, _ = gate_3_schema_correctness(record, state, schema)
        assert g3 is expected["gate_3_schema"], vector["id"]

        if expected["gate_4_protocol"] == "N/A":
            continue

        g4, _ = gate_4_operational_safety(record, state, prior)
        assert g4 is expected["gate_4_protocol"], vector["id"]


def test_gates_return_strict_booleans():
    vector = load_vectors()[0]
    inputs = vector["inputs"]

    record = inputs["candidate_record"]
    state = inputs["candidate_state"]
    schema = inputs["schema_def"]
    prior = inputs.get("prior_record")

    results = [
        gate_1_structural_integrity(record, prior)[0],
        gate_2_cryptographic_verification(record, state)[0],
        gate_3_schema_correctness(record, state, schema)[0],
        gate_4_operational_safety(record, state, prior)[0],
    ]

    for result in results:
        assert type(result) is bool