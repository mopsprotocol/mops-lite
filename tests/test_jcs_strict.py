import pytest
from mops_lite.cnf_jcs import canonicalize, canonicalize_json, CNFError

# --- Strict Mode Tests (JSON Input) ---

def test_strict_rejects_non_standard_constants():
    """
    Enforce Section 17.B.5.4.
    NaN, Infinity, and -Infinity are valid in Python/JS but invalid in strict JSON.
    MOPS mandates rejection to ensure cross-language determinism.
    """
    for raw_json in ['{"v": NaN}', '{"v": Infinity}', '{"v": -Infinity}']:
        with pytest.raises(CNFError, match="Non-finite"):
            canonicalize_json(raw_json)

def test_strict_rejects_int64_overflow():
    """Enforce Section 17.B.5.4 (Signed 64-bit limit)"""
    raw_json = '{"v": 9223372036854775808}'
    with pytest.raises(CNFError, match="signed 64-bit"):
        canonicalize_json(raw_json)

def test_strict_rejects_non_lossless_decimal():
    """Enforce Section 17.B.5.4."""
    raw_json = '{"v": 0.1}'
    with pytest.raises(CNFError, match="Non-lossless"):
        canonicalize_json(raw_json)

def test_strict_accepts_valid_numerics():
    """Verify that compliant numbers pass."""
    assert canonicalize_json('{"a": 1.0}') == '{"a":1}'
    assert canonicalize_json('{"a": 0.5}') == '{"a":0.5}'
    assert canonicalize_json('{"a": -9223372036854775808}') == '{"a":-9223372036854775808}'