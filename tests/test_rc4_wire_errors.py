from mops_lite import MOPSLiteClient


def _context():
    return {
        "agent_id": "agent:test",
        "timestamp": "2026-01-01T00:00:00.000Z",
    }


def test_unknown_request_member_is_structured(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "errors.jsonl"))
    response = client.execute(
        {
            "mop_version": "1.0",
            "namespace": "personal/errors",
            "operation": "QUERY",
            "context": _context(),
            "adapterMeta": {},
        }
    )
    assert response["status"] == "INVALID"
    assert response["error"]["class"] == "GrammarError"


def test_missing_query_namespace_is_namespace_error(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "missing-query.jsonl"))
    response = client.execute(
        {
            "mop_version": "1.0",
            "namespace": "personal/missing",
            "operation": "QUERY",
            "context": _context(),
        }
    )
    assert response["status"] == "INVALID"
    assert response["error"]["class"] == "NamespaceError"


def test_missing_history_namespace_is_namespace_error(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "missing-history.jsonl"))
    response = client.execute(
        {
            "mop_version": "1.0",
            "namespace": "personal/missing",
            "operation": "HISTORY",
            "context": _context(),
        }
    )
    assert response["status"] == "INVALID"
    assert response["error"]["class"] == "NamespaceError"
    assert "history" not in response


def test_unavailable_query_projection_is_execution_error(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "projection.jsonl"))
    client.commit(
        {"value": 1},
        namespace="personal/projection",
        schema_version="1.0",
        agent="agent:test",
        timestamp="2026-01-01T00:00:00.000Z",
        sanitize=False,
    )
    response = client.execute(
        {
            "mop_version": "1.0",
            "namespace": "personal/projection",
            "operation": "QUERY",
            "context": _context(),
            "targetSchemaVersion": "2.0",
        }
    )
    assert response["status"] == "ERROR"
    assert response["error"]["class"] == "ExecutionError"
    assert "state" not in response


def test_render_requires_explicit_template_version(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "render-version.jsonl"))
    response = client.execute(
        {
            "mop_version": "1.0",
            "namespace": "personal/render",
            "operation": "RENDER",
            "context": _context(),
            "templateId": "template:test",
        }
    )
    assert response["status"] == "INVALID"
    assert response["error"]["class"] == "GrammarError"


def test_unavailable_render_is_execution_error(tmp_path):
    client = MOPSLiteClient(path=str(tmp_path / "render.jsonl"))
    response = client.execute(
        {
            "mop_version": "1.0",
            "namespace": "personal/render",
            "operation": "RENDER",
            "context": _context(),
            "templateId": "template:test",
            "templateVersion": "1.0",
        }
    )
    assert response["status"] == "ERROR"
    assert response["error"]["class"] == "ExecutionError"
