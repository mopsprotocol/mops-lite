from __future__ import annotations

from mops_lite.cnf_jcs import canonicalize_json


def test_cnf_golden_vector_strict_json() -> None:
    """
    Golden vector for Gate-2 CNF (Strict JSON mode).

    Covers:
      - Key sorting (lexicographic)
      - NFC normalisation (e + ◌́ -> é)
      - Int64 boundaries (−2^63 .. 2^63−1)
      - -0.0 normalisation -> 0
      - String escaping (newline, quote, backslash)
      - Nested arrays/objects, booleans, null
    """
    raw_json = (
        '{"ns":"auto/demo","key":"note:1","payload":{'
        '"text":"Cafe\\u0301",'
        '"ints":[-9223372036854775808,0,9223372036854775807],'
        '"flags":[true,false,null],'
        '"z":-0.0,'
        '"arr":['
        '{"b":2,"a":1},'
        '{"s":"line\\nquote\\"slash\\\\","u":"Ω"}'
        ']'
        '}}'
    )

    expected = (
        '{"key":"note:1","ns":"auto/demo","payload":{'
        '"arr":[{"a":1,"b":2},{"s":"line\\nquote\\"slash\\\\","u":"Ω"}],'
        '"flags":[true,false,null],'
        '"ints":[-9223372036854775808,0,9223372036854775807],'
        '"text":"Café",'
        '"z":0'
        '}}'
    )

    out1 = canonicalize_json(raw_json)
    out2 = canonicalize_json(raw_json)

    assert out1 == expected
    assert out2 == expected
    assert out1 == out2