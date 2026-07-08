from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional

from mops_lite import MOPSLiteClient

FIXED_TIMESTAMPS = {
    "t0": "2026-01-01T00:00:00.000Z",
    "t1": "2026-01-01T00:00:01.000Z",
    "t2": "2026-01-01T00:00:02.000Z",
}


def _capture(client: MOPSLiteClient, vector_id: str, *, namespace: str, key: str, prior_id: Optional[str] = None, **commit_args: Any) -> Dict[str, Any]:
    receipt = client.commit(namespace=namespace, key=key, **commit_args)
    envelope = client.history(namespace, key)[-1]
    return {
        "id": vector_id,
        "priorId": prior_id,
        "request": {"namespace": namespace, "key": key, **commit_args},
        "expected": {
            "state": envelope["state"],
            "commitRecord": envelope["commitRecord"],
            "commitId": receipt.commit_id,
            "schemaDef": envelope["adapterMeta"]["schemaDef"],
        },
    }


def build_reference_data(work_dir: Path) -> tuple[list[Dict[str, Any]], Dict[str, Any]]:
    vectors: list[Dict[str, Any]] = []
    zero = _capture(MOPSLiteClient(path=str(work_dir / "zero.jsonl")), "zero-config-ingestion", payload={"text": "Hello"}, namespace="demo", key="note:1", agent="agent:reference", timestamp=FIXED_TIMESTAMPS["t0"], sanitize=False)
    vectors.append(zero)

    common = {"payload": {"stressLevel": "high"}, "namespace": "personal/health/stress", "key": "current", "schema_version": "1.0", "agent": "agent:companion", "timestamp": FIXED_TIMESTAMPS["t0"], "sanitize": False}
    firewall_a = _capture(MOPSLiteClient(path=str(work_dir / "firewall-a.jsonl")), "normative-firewall-a", provenance={"model": "model-a", "confidence": 0.89}, **common)
    firewall_b = _capture(MOPSLiteClient(path=str(work_dir / "firewall-b.jsonl")), "normative-firewall-b", provenance={"model": "model-b", "confidence": 0.11}, **common)
    vectors.extend([firewall_a, firewall_b])

    chain = MOPSLiteClient(path=str(work_dir / "chain.jsonl"))
    genesis = _capture(chain, "chain-genesis", payload={"status": "active", "revision": 1}, namespace="personal/document", key="primary", schema_version="1.0", agent="agent:writer", timestamp=FIXED_TIMESTAMPS["t0"], sanitize=False)
    update = _capture(chain, "chain-update", prior_id="chain-genesis", payload={"status": "active", "revision": 2}, namespace="personal/document", key="primary", operation="UPDATE", schema_version="1.0", agent="agent:writer", timestamp=FIXED_TIMESTAMPS["t1"], sanitize=False)
    redaction = _capture(chain, "chain-redaction", prior_id="chain-update", payload=None, namespace="personal/document", key="primary", operation="REDACT", schema_version="1.0", agent="user:owner", policy_context={"reason": "user-requested erasure", "policyRef": "POL-ERASURE-001"}, timestamp=FIXED_TIMESTAMPS["t2"], sanitize=False)
    vectors.extend([genesis, update, redaction])

    version = "auto/personal/coercion/current/v1"
    schema = {"$id": version, "version": version, "fields": {"enabled": {"type": "boolean", "required": True}, "count": {"type": "integer", "required": True}}}
    coercion = _capture(MOPSLiteClient(path=str(work_dir / "coercion.jsonl")), "auto-schema-coercion", payload={"enabled": "true", "count": "7"}, namespace="personal/coercion", key="current", schema_version=version, schema_def=schema, agent="agent:coercer", timestamp=FIXED_TIMESTAMPS["t0"], sanitize=False)
    vectors.append(coercion)

    edge = _capture(MOPSLiteClient(path=str(work_dir / "jcs-edge.jsonl")), "jcs-key-number-edge", payload={"\ue000": "bmp", "\U0001f600": "supplementary", "small": 1e-7}, namespace="conformance/cnf", key="edge", schema_version="1.0", agent="agent:jcs", timestamp=FIXED_TIMESTAMPS["t0"], sanitize=False)
    vectors.append(edge)

    artefacts = {
        "contract": "mops-lite-v1",
        "generator": "generate_reference_workflows.py:MOPSLiteClient",
        "workflows": {vector["id"]: {"state": vector["expected"]["state"], "commitRecord": vector["expected"]["commitRecord"], "commitId": vector["expected"]["commitId"]} for vector in vectors},
        "relations": {
            "normativeFirewall": {"sameStateHash": firewall_a["expected"]["commitRecord"]["newState"] == firewall_b["expected"]["commitRecord"]["newState"], "differentCommitId": firewall_a["expected"]["commitId"] != firewall_b["expected"]["commitId"]},
            "chain": {"genesisToUpdate": update["expected"]["commitRecord"]["oldState"] == genesis["expected"]["commitRecord"]["newState"], "updateToRedaction": redaction["expected"]["commitRecord"]["oldState"] == update["expected"]["commitRecord"]["newState"], "redactionIsTombstone": redaction["expected"]["state"] is None},
        },
    }
    return vectors, artefacts


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def generate(output_root: Path) -> Dict[str, Path]:
    output_root = output_root.resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="mops-reference-") as directory:
        vectors, artefacts = build_reference_data(Path(directory))
    reference_dir = output_root / "tests" / "reference_data"
    vector_path = output_root / "tests" / "vectors_client.json"
    artefact_path = reference_dir / "reference-artifacts.json"
    sample_path = reference_dir / "mops.db.jsonl"
    _write_json(vector_path, vectors)
    _write_json(artefact_path, artefacts)
    if sample_path.exists():
        sample_path.unlink()
    MOPSLiteClient(path=str(sample_path)).commit({"text": "Hello"}, namespace="demo", key="note:1", agent="agent:reference", timestamp=FIXED_TIMESTAMPS["t0"], sanitize=False)
    return {"vectors": vector_path, "artefacts": artefact_path, "sample": sample_path}


def main() -> None:
    parser = argparse.ArgumentParser(description="Regenerate checked-in MOPS-Lite reference artefacts.")
    parser.add_argument("--output-root", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    for name, path in generate(args.output_root).items():
        print(f"{name}: {path}")


if __name__ == "__main__":
    main()
