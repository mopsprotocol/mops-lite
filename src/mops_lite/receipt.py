from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional


@dataclass(frozen=True)
class Receipt:
    commit_id: str
    state_hash: str
    namespace: str
    key: str
    timestamp: str
    schema_version: Optional[str] = None
    meta: Optional[Dict[str, Any]] = None

    @property
    def schema_id(self) -> Optional[str]:
        """Deprecated compatibility alias for pre-0.1 callers."""
        return self.schema_version
