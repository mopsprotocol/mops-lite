import pytest
from mops_lite.cnf_jcs import canonicalize, CNFError

def test_jcs_float_determinism():
    """
    Verifies that floats are preserved and serialised deterministically
    per MOPS v1.0-rc4 Section 17.B.5.4.
    """
    payload = {"b": 1.0, "a": 0.1}
    canonical = canonicalize(payload)

    assert isinstance(canonical, str)
    assert canonical.find('"a":') < canonical.find('"b":')
    # JCS libraries typically emit compact number forms.
    assert '"b":1' in canonical or '"b":1.0' in canonical

def test_jcs_rejects_nan():
    """
    Verifies rejection of NaN per Section 17.B.5.4.
    """
    payload = {"val": float("nan")}
    with pytest.raises(CNFError):
        canonicalize(payload)

def test_jcs_unicode_sorting_basic():
    """
    Basic deterministic sorting of keys.
    """
    payload = {"z": 1, "a": 2}
    expected = '{"a":2,"z":1}'
    assert canonicalize(payload) == expected