from __future__ import annotations
from typing import Any, Dict, Iterable, Optional, Set, Tuple
import copy

DEFAULT_DENY_KEYS: Set[str] = {
    "_thought_chain",
    "confidence_score",
    "trace_id",
    "tracing_id",
    "debug",
    "diagnostics",
    "retrieval_score",
    "similarity",
    "score",
}

DEFAULT_DENY_PREFIXES: Tuple[str, ...] = (
    "langchain.",
    "llama_index.",
)

def sanitize_payload(
    payload: Any,
    *,
    deny_keys: Optional[Iterable[str]] = None,
    deny_prefixes: Optional[Iterable[str]] = None,
    allow_keys: Optional[Iterable[str]] = None,
) -> Any:
    """Remove transient / stochastic metadata from payloads.

    Conservative default stripping for dict keys commonly emitted by RAG frameworks.
    """
    deny_keys_set = set(deny_keys) if deny_keys is not None else set(DEFAULT_DENY_KEYS)
    deny_prefixes_t = tuple(deny_prefixes) if deny_prefixes is not None else DEFAULT_DENY_PREFIXES
    allow_keys_set = set(allow_keys) if allow_keys is not None else set()

    def should_drop_key(k: str) -> bool:
        if k in allow_keys_set:
            return False
        if k in deny_keys_set:
            return True
        return any(k.startswith(p) for p in deny_prefixes_t)

    def walk(x: Any) -> Any:
        if isinstance(x, dict):
            out: Dict[str, Any] = {}
            for k, v in x.items():
                if isinstance(k, str) and should_drop_key(k):
                    continue
                out[k] = walk(v)
            return out
        if isinstance(x, list):
            return [walk(v) for v in x]
        return x

    return walk(copy.deepcopy(payload))
