from mops_lite import MOPSLiteClient


def test_store_roundtrip(tmp_path):
    db = tmp_path / "db.jsonl"
    m = MOPSLiteClient(path=str(db))
    m.commit(
        {"x": 1},
        namespace="auto/test",
        key="k",
        agent="agent:test",
        timestamp="2026-01-01T00:00:00.000Z",
    )
    objects = [m.query("auto/test")]
    assert len(objects) == 1
    assert objects[0]["x"] == 1
    history = m.history("auto/test")
    assert len(history) == 1
