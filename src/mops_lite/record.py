from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional


@dataclass(frozen=True)
class CommitRecordV1:
    """Canonical MOPS v1 Commit Record.

    Adapter-local key, State, metadata and CommitID are intentionally excluded.
    """

    namespace: str
    schema_version: str
    old_state: Optional[str]
    new_state: str
    operation: str
    agent: str
    timestamp: str
    policy_context: Optional[Dict[str, Any]] = None
    provenance: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        record: Dict[str, Any] = {
            "namespace": self.namespace,
            "schemaVersion": self.schema_version,
            "oldState": self.old_state,
            "newState": self.new_state,
            "operation": self.operation,
            "agent": self.agent,
            "timestamp": self.timestamp,
        }
        if self.policy_context is not None:
            record["policyContext"] = self.policy_context
        if self.provenance is not None:
            record["provenance"] = self.provenance
        return record
