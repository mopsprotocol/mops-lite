from mops_lite.sanitize import sanitize_payload

def test_sanitize_strips_defaults():
    payload = {"text":"x", "_thought_chain":"nope", "langchain.foo": 1, "nested": {"trace_id":"t", "ok":2}}
    out = sanitize_payload(payload)
    assert "_thought_chain" not in out
    assert "langchain.foo" not in out
    assert "trace_id" not in out["nested"]
    assert out["nested"]["ok"] == 2
