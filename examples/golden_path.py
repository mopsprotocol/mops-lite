"""Self-checking MOPS-Lite v0.1.0 golden path."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Dict, Optional, Union

if not __debug__:
    raise RuntimeError(
        "Golden Path verification requires assertions; rerun Python without -O."
    )

from mops_lite import MOPSLiteClient
from mops_lite.hashing import commit_id, compute_state_hash

NAMESPACE = "personal/preferences/communication"
AGENT_ID = "agent:golden-path-reviewer"
EXPECTED_COMMIT_METADATA = {
    "commitId": "sha256:fab5f3299228be50d61d93e83bd7a4c3622b31c1e938847926068a46931f0289",
    "stateHash": "sha256:6db3f524d9d416b7d3333c20bf46036db00d948707241daacbb881325aa12835",
    "schemaVersion": "1.0",
    "timestamp": "2026-01-01T00:00:00.000Z",
}
EXPECTED_UPDATE_METADATA = {
    "commitId": "sha256:05c67501c03c9305eceb244f8dd9f79be7be3df558fa9924ae7dac3e1819a668",
    "stateHash": "sha256:7b4f6496e86fb92f897245f07733d10ee79fba00f6c16ad40a451f095e233fda",
    "schemaVersion": "1.0",
    "timestamp": "2026-01-01T00:00:01.000Z",
}


def _context(timestamp: str) -> Dict[str, str]:
    return {"agent_id": AGENT_ID, "timestamp": timestamp}


def _run(db_path: Path) -> None:
    client = MOPSLiteClient(path=str(db_path))

    commit_response = client.execute(
        {
            "mop_version": "1.0",
            "namespace": NAMESPACE,
            "operation": "COMMIT",
            "context": _context("2026-01-01T00:00:00.000Z"),
            "schemaVersion": "1.0",
            "payload": {
                "responseStyle": "concise",
                "includeTechnicalDetail": True,
            },
        }
    )
    assert commit_response["status"] == "OK", commit_response
    assert commit_response["state"] == {
        "responseStyle": "concise",
        "includeTechnicalDetail": True,
    }
    assert commit_response["metadata"] == EXPECTED_COMMIT_METADATA

    update_response = client.execute(
        {
            "mop_version": "1.0",
            "namespace": NAMESPACE,
            "operation": "UPDATE",
            "context": _context("2026-01-01T00:00:01.000Z"),
            "schemaVersion": "1.0",
            "payload": {"responseStyle": "analytical"},
        }
    )
    assert update_response["status"] == "OK", update_response
    assert update_response["state"] == {
        "responseStyle": "analytical",
        "includeTechnicalDetail": True,
    }
    assert update_response["metadata"] == EXPECTED_UPDATE_METADATA

    query_request = {
        "mop_version": "1.0",
        "namespace": NAMESPACE,
        "operation": "QUERY",
        "context": _context("2026-01-01T00:00:02.000Z"),
    }
    query_before_rejection = client.execute(query_request)
    assert query_before_rejection == {
        "status": "OK",
        "state": update_response["state"],
        "metadata": update_response["metadata"],
    }

    history_request = {
        "mop_version": "1.0",
        "namespace": NAMESPACE,
        "operation": "HISTORY",
        "context": _context("2026-01-01T00:00:03.000Z"),
    }
    history_before_rejection = client.execute(history_request)
    assert history_before_rejection["status"] == "OK", history_before_rejection
    records = history_before_rejection["history"]
    assert len(records) == 2, records

    commit_record, update_record = records
    assert commit_record == {
        "namespace": NAMESPACE,
        "schemaVersion": "1.0",
        "oldState": None,
        "newState": commit_response["metadata"]["stateHash"],
        "operation": "COMMIT",
        "agent": AGENT_ID,
        "timestamp": "2026-01-01T00:00:00.000Z",
    }
    assert update_record == {
        "namespace": NAMESPACE,
        "schemaVersion": "1.0",
        "oldState": commit_record["newState"],
        "newState": update_response["metadata"]["stateHash"],
        "operation": "UPDATE",
        "agent": AGENT_ID,
        "timestamp": "2026-01-01T00:00:01.000Z",
    }
    assert all("commitId" not in record for record in records)

    assert compute_state_hash(commit_response["state"], commit_record) == (
        commit_record["newState"]
    )
    assert compute_state_hash(update_response["state"], update_record) == (
        update_record["newState"]
    )
    assert commit_id(commit_record) == commit_response["metadata"]["commitId"]
    assert commit_id(update_record) == update_response["metadata"]["commitId"]

    rejection_response = client.execute(
        {
            "mop_version": "1.0",
            "namespace": NAMESPACE,
            "operation": "UPDATE",
            "context": _context("2026-01-01T00:00:04.000Z"),
            "schemaVersion": "2.0",
            "payload": {"responseStyle": "verbose"},
        }
    )
    assert rejection_response == {
        "status": "INVALID",
        "error": {
            "class": "SchemaError",
            "message": "UPDATE schemaVersion must equal the active binding '1.0'",
        },
    }

    query_after_rejection = client.execute(
        {
            **query_request,
            "context": _context("2026-01-01T00:00:05.000Z"),
        }
    )
    history_after_rejection = client.execute(
        {
            **history_request,
            "context": _context("2026-01-01T00:00:06.000Z"),
        }
    )
    assert query_after_rejection == query_before_rejection
    assert history_after_rejection == history_before_rejection

    print("MOPS-Lite v0.1.0 Golden Path")
    print("COMMIT   OK  StateHash and CommitID verified")
    print("UPDATE   OK  partial State transition verified")
    print("QUERY    OK  authoritative State verified")
    print("HISTORY  OK  2 ordered Commit Records verified")
    print("REJECT   INVALID / SchemaError")
    print("UNCHANGED OK  State and history unchanged after rejection")
    print("Golden Path completed successfully")


def run_golden_path(
    db_path: Optional[Union[str, Path]] = None,
) -> None:
    """Execute the golden path against a supplied or temporary JSONL store."""
    if db_path is not None:
        _run(Path(db_path))
        return

    with tempfile.TemporaryDirectory(prefix="mops-lite-golden-path-") as directory:
        _run(Path(directory) / "memory.jsonl")


if __name__ == "__main__":
    run_golden_path()
