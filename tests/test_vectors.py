import hashlib
import json
from pathlib import Path

import pytest

from mops_lite.cnf_jcs import CNFError, canonicalize_json

VECTOR_FILE = Path(__file__).parent / "vectors_cnf.jsonl"


def load_vectors():
    if not VECTOR_FILE.exists():
        return []
    with VECTOR_FILE.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


@pytest.mark.parametrize("vector", load_vectors(), ids=lambda value: value["id"])
def test_golden_vectors(vector):
    """Execute normative CNF vectors against the SDK canonicaliser."""
    input_text = vector["input_json"]

    if "expected_error" in vector:
        with pytest.raises(CNFError) as exc_info:
            canonicalize_json(input_text)
        expected = vector["expected_error"]
        actual = str(exc_info.value)
        assert expected.casefold() in actual.casefold(), (
            f"Vector {vector['id']}: Expected error containing "
            f"'{expected}', got '{actual}'"
        )
        return

    try:
        result = canonicalize_json(input_text)
    except CNFError as exc:
        pytest.fail(f"Vector {vector['id']} failed to canonicalize: {exc}")

    assert result == vector["expected_canonical"], (
        f"Canonical mismatch for {vector['id']}"
    )

    if "expected_sha256" in vector:
        digest = hashlib.sha256(result.encode("utf-8")).hexdigest()
        assert digest == vector["expected_sha256"], (
            f"Hash mismatch for {vector['id']}"
        )
