# mops-lite

Reference Python SDK for deterministic MOPS-Lite memory operations.

MOPS-Lite is the executable starter profile for the Memory Operating System Protocol Standard (MOPS). It demonstrates how AI memory can be treated as deterministic, schema-bound, auditable state rather than ad hoc application notes, prompt history, or opaque vendor memory.

## Why this exists

A normal application can store a memory-like note as mutable JSON:

```json
{
  "text": "User prefers concise technical summaries."
}
```

That is useful, but it does not define a portable memory contract. It does not say which operation created the state, which schema version admitted it, what the prior state was, how retries behave, whether deletion is final, or how another agent can verify the same outcome.

MOPS-Lite turns the same idea into protocol-governed memory:

- a Namespace identifies the Memory Object;
- an Auto-Schema or explicit Schema Version binds State structure;
- a StateHash anchors canonical State content;
- a CommitID and RequestFingerprint make accepted transitions auditable;
- structured Status Codes and ErrorObjects make failure behaviour deterministic;
- terminal DELETE/REDACT behaviour prevents further mutation.

MOPS-Lite is intentionally small. It is a reference SDK and developer starting point, not a production storage service.

## Start here

For a clean, self-checking technical review, run the
[10-Minute Golden Path Walkthrough](docs/golden-path.md). The fixed
`golden-path-v1` reviewer path exercises
`COMMIT → UPDATE → QUERY → HISTORY` through the canonical
`execute(request)` boundary, recomputes StateHashes and CommitIDs, and verifies
that a rejected UPDATE leaves State and history unchanged.

For local evaluation:

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
python generate_reference_workflows.py
```

Minimal helper usage:

```python
from mops_lite import MOPSLiteClient

mops = MOPSLiteClient(path="./mops-lite.db.jsonl")
receipt = mops.commit(
    {"text": "Hello"},
    namespace="demo",
    key="note:1",
    agent="agent:example",
    timestamp="2026-01-01T00:00:00.000Z",
)

print(receipt.commit_id)
print(mops.query("demo"))
```

Canonical execution uses a complete Request:

```python
response = mops.execute({
    "mop_version": "1.0",
    "namespace": "demo",
    "operation": "QUERY",
    "context": {
        "agent_id": "agent:example",
        "timestamp": "2026-01-01T00:00:01.000Z",
    },
})

print(response["status"])
print(response["state"])
```

## Public boundaries

`MOPSLiteClient.execute(request)` is the canonical M-OP boundary. It validates the closed Request grammar and always returns a structured Response with `status` and, on failure, a canonical `error` object.

`MOPSLiteClient.commit()` is the lower-level Python helper. Agent Identity and timestamp are required explicit inputs. The helper derives StateHash, CommitID and RequestFingerprint, runs Gates 1–4, and persists only accepted transitions.

`query_local(namespace, key)` is an adapter diagnostic only and is not part of the canonical M-OP boundary.

## rc4 behaviour

- One canonical Namespace identifies one Memory Object.
- An adapter-local key may seed Auto-Schema identity but cannot create a second chain under the same Namespace or be rebound.
- `query(namespace)` returns the current semantic State directly without requiring or exposing an adapter key.
- Canonical QUERY places that State in top-level `state`; interpretation data appears only in sibling `metadata`.
- Canonical COMMIT, UPDATE, DELETE, and REDACT success places the exact persisted semantic State in top-level `state` and receipt fields only in sibling `metadata`; DELETE and REDACT therefore return `state: null`.
- A DELETE- or REDACT-created null State is final: no later COMMIT, UPDATE, DELETE, or REDACT transition may be appended. An exact retry of the accepted destructive Request returns its original outcome without adding history.
- Canonical QUERY and HISTORY against a missing Namespace return `INVALID` with `NamespaceError`.
- RENDER requires explicit non-empty `templateId` and `templateVersion` members.
- `targetSchemaVersion` projection and RENDER execution are unavailable in this starter client and return `ERROR` with `ExecutionError`.
- UPDATE uses the immutable active Schema Version and core partial-update semantics.
- DELETE and REDACT require an existing object, the active Schema Version, Object-valued `policyContext`, and canonical JSON `null` State.
- Exact mutation retries are deduplicated by the complete closed RequestFingerprint and the accepted prior-head binding.
- Wire failures are projected to canonical Status Codes and ErrorObjects.

## LocalJSONStore concurrency boundary

`LocalJSONStore` serialises compare-and-append operations only among adapters using the same resolved file path within one Python process. It MUST NOT be shared by independent worker processes. Multi-process or distributed deployments require a transactional storage adapter that provides atomic compare-and-append across every writer.

## Retrieval-time StateHash verification

MOPS v1.0-rc4 requires adapters to validate stored StateHash values on retrieval and to reject mismatched or tampered StateInstances (§§ 3.5.2, 3.6.7, 3.6.9). **MOPS-Lite v0.1.0 does not perform this check**: its adapters return stored State without comparing it with the stored StateHash, so an edited current State can be served by QUERY with `OK`. This is a confirmed conformance gap in v0.1.0. The correction described below is proposed for the v0.1.1 maintenance release.

With this correction, both bundled adapters (`LocalJSONStore` and `InMemoryStore`) recompute a temporary StateHash for every persisted envelope of a Namespace whenever that Namespace is retrieved, including inside the compare-and-append critical section, and compare it with the stored, authoritative value. A mismatch is reported as `ERROR` / `ExecutionError`; QUERY, HISTORY and mutations on the affected Namespace fail closed, nothing is appended, and stored records are never repaired or rewritten. Other Namespaces remain readable. A stored record that cannot be decoded, parsed, or attributed to a Namespace valid under the canonical grammar fails the whole store closed, because it may belong to any Namespace. Verifying the whole Namespace on every retrieval is a conservative reference-adapter policy whose cost grows with history length; it is not a claim that rc4 prescribes that strategy for production adapters.

Retrieval-time verification detects State content that no longer matches its stored StateHash. It does **not** detect whole-store rollback, removal of the newest records, internally consistent fabricated records, edits to the top-level `extensions` member (which rc4 excludes from StateHash), or edits to Commit Record fields outside StateHash, such as Agent identity or timestamp; nor does it establish record authenticity or current-head freshness. Those boundaries are described below. See [`tests/test_retrieval_integrity.py`](tests/test_retrieval_integrity.py).

## LocalJSONStore rollback-detection boundary

The default `LocalJSONStore` reads both history and the current Namespace head from the same local JSONL file. It has no independently trusted checkpoint of the latest accepted head. Restoring an earlier, internally consistent copy of the entire file can therefore hide later accepted transitions without triggering an error from QUERY or HISTORY. The same applies if only the newest records are removed from the end of the file.

The non-conformance characterisation tests in [`tests/test_known_limitation_localjson_rollback.py`](tests/test_known_limitation_localjson_rollback.py) demonstrate both cases: QUERY and HISTORY return `OK` with the earlier State and one-record history, including when opened by a new client. This is a limitation of this reference storage configuration. Whether rollback detection belongs at the protocol level is an open review question. Deployments requiring rollback detection need an independently protected checkpoint or equivalent external assurance mechanism.

## LocalJSONStore REDACT and historical plaintext boundary

A successful `DELETE` or `REDACT` through the reference client commits a terminal canonical `null` State, so ordinary QUERY no longer returns the prior State. The default `LocalJSONStore` nevertheless appends unencrypted JSONL envelopes and does **not** remove or encrypt previously persisted State payloads. Earlier plaintext therefore remains readable by anyone with raw access to the store file. Removing the terminal DELETE/REDACT record can also expose that earlier State through QUERY again, as observed in an informal maintainer test; this is **not** yet an independent agmi result.

Do not interpret the adapter's successful `REDACT` response as physical erasure, cryptographic shredding, or protection against file-level access and rollback. Deployments requiring stronger confidentiality or irreversible historical-payload unavailability need separate protected storage, encryption/key management, and applicable retention controls. Through the canonical interface the redaction holds: QUERY returns `null`, and HISTORY returns Commit Records that carry StateHashes, not historical payloads. Under MOPS v1.0-rc4, physically removing or cryptographically shredding earlier payload bytes is optional (§ 5.3.6.6; informative § 16.5), so retaining them is not in itself a conformance failure. Whether “permanently unavailable” (§ 5.3.6.3) should also hold against storage-level rollback is the same open question as the rollback boundary above.

## Package metadata

- Package name: `mops-lite`
- Version: `0.1.0`
- Python: `>=3.9`
- Licence: Apache-2.0

## Licence

Apache License, Version 2.0. See `LICENSE` and `NOTICE`.

The conformance fixtures under `tests/fixtures/` are verbatim copies from the `mopsprotocol/mops-spec` repository under the same licence. See `tests/fixtures/README.md`.

The MOPS and MOPS-Lite names are not licensed under Apache-2.0; see the spec repository's `TRADEMARKS.md`.

## Development

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
python generate_reference_workflows.py
python -m build
```

The MOPS specification and conformance vectors are normative. This package is an executable reference and developer starting point, not a hardened production service.
