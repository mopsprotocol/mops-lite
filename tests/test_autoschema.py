from mops_lite.autoschema import infer_schema

def test_infer_schema_basic():
    s = infer_schema({"a": 1, "b": ["x", "y"], "c": {"d": True}})
    assert s["schema"] == "auto_preview_v1"
    assert s["root"]["type"] == "object"
    assert "properties" in s["root"]
