import json
from pathlib import Path

from generate_reference_workflows import generate
from mops_lite.hashing import commit_id, compute_state_hash
from mops_lite.reference_validator import validate_candidate

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_DATA = ROOT / "tests" / "reference_data"
VECTOR_PATH = ROOT / "tests" / "vectors_client.json"
ARTEFACT_PATH = REFERENCE_DATA / "reference-artifacts.json"
SAMPLE_PATH = REFERENCE_DATA / "mops.db.jsonl"


def test_checked_in_reference_files_match_real_client_generation(tmp_path):
    generated = generate(tmp_path)

    assert generated["vectors"].read_bytes() == VECTOR_PATH.read_bytes()
    assert generated["artefacts"].read_bytes() == ARTEFACT_PATH.read_bytes()
    assert generated["sample"].read_bytes() == SAMPLE_PATH.read_bytes()


def test_generated_client_vectors_are_self_consistent():
    vectors = json.loads(VECTOR_PATH.read_text(encoding="utf-8"))
    records_by_id = {}

    for vector in vectors:
        expected = vector["expected"]
        record = expected["commitRecord"]
        state = expected["state"]
        schema = expected["schemaDef"]
        prior_id = vector.get("priorId")
        prior_record = records_by_id.get(prior_id)

        result = validate_candidate(
            record,
            state,
            schema,
            prior_record,
            state_is_prepared=True,
        )

        assert result.ok, f"{vector['id']}: {result.message}"
        assert record["newState"] == compute_state_hash(state, record)
        assert expected["commitId"] == commit_id(record)
        records_by_id[vector["id"]] = record


def test_reference_files_exclude_pre_contract_shapes():
    combined = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (VECTOR_PATH, ARTEFACT_PATH, SAMPLE_PATH)
    )

    assert '"schemaId"' not in combined
    assert "auto/preview_v1" not in combined
    assert "sha256:prev..." not in combined
    assert '"payload": {"text": "Hello"}, "oldState"' not in combined
