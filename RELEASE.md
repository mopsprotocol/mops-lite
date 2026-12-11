# mops-lite v0.1.1 Release Notes

## Scope

v0.1.1 is an SDK maintenance release against the unchanged MOPS v1.0-rc4 specification. It corrects F-018, a retrieval-time StateHash validation conformance gap in v0.1.0. The original v0.1.0 tag, golden-path-v1 tag, rc4 conformance vectors and specification SDK reference pin remain unchanged.

## Corrected behaviour

Both bundled adapters (LocalJSONStore and InMemoryStore) verify every persisted envelope in the requested Namespace using the existing Gate 2 cryptographic verification routine. Verification also runs inside the compare-and-append critical section. A stored StateHash mismatch fails closed with `ERROR` / `ExecutionError` at the canonical execute boundary; no partial result or additional record is produced. Stored records and hashes are not repaired or rewritten.

Records that cannot be decoded, parsed or attributed to a valid Namespace fail the entire store closed; attributable content corruption is isolated to the affected Namespace. Whole-Namespace verification is a conservative reference-adapter policy with cost that grows with history length, not a universal rc4 scan requirement.

The fix implements the existing requirements in rc4 §§3.5.2, 3.6.7 and 3.6.9, computing a temporary digest for comparison without replacing the authoritative stored StateHash. No new wire fields, error classes, hash scopes or operation semantics are introduced.

Implementation: [PR #7](https://github.com/mopsprotocol/mops-lite/pull/7), reviewed head `290437357c1794974c648e8623aab7b35f0c73d4`, merged as `0193ab55f118908da65b77fac443a40eef02fd69`.

## Validation evidence

- [Implementation PR CI](https://github.com/mopsprotocol/mops-lite/actions/runs/48803717430): all ten jobs passed, including the Python 3.9–3.14 matrix and packaging/hygiene checks. The Python 3.13 job recorded 199 passing tests; the new retrieval-integrity test file contributes 44 cases.
- The three released-SDK Golden Path jobs exercise the original pinned v0.1.0, not v0.1.1. The branch suite also contains an executable Golden Path test using the checked-out SDK.
- Implementer-reported separate characterisation runs: F-016 rollback/truncation remains undetected, F-019's seven cases remain unchanged, and the three F-018 tamper cases now reject edited State. No new independent agmi benchmark result is claimed.

## Remaining boundaries

StateHash verification does not establish whole-store rollback or valid-prefix truncation detection, completeness, authenticity, freshness, or unique revision-occurrence identity. It does not detect all syntactically valid Namespace reassignments, internally consistent fabricated records, edits to top-level extensions excluded by HashScope, or edits to non-hash-contributing Commit Record fields such as Agent identity and timestamp. CommitID verification, external anchoring, client mutation preconditions and physical or cryptographic erasure are not introduced. The existing LocalJSONStore plaintext-retention and single-process concurrency boundaries remain applicable.

The package remains a reference SDK, not a complete MOPS-Lite implementation or a hardened production storage service. See README.md for details.

## Release provenance

The original rc4 SDK baseline remains v0.1.0 at `de1f3c14faa3b9235987f5625d3033703f95a017`. v0.1.1 is a separately versioned corrective SDK release, not a replacement for that historical specification pin.

---

# mops-lite v0.1.0 Release Notes

mops-lite v0.1.0 is the reference Python SDK baseline for the MOPS v1.0-rc4 release candidate.

It demonstrates deterministic MOPS-Lite memory operations through a small local SDK and a canonical `MOPSLiteClient.execute(request)` boundary. The package is intended for review, experimentation, conformance inspection, and developer orientation.

## Release intent

The v0.1.0 release supports the public rc4 review package by providing:

- an executable reference for the MOPS-Lite conformance profile;
- deterministic StateHash, CommitID, and RequestFingerprint behaviour;
- closed Request grammar handling through `execute(request)`;
- structured Response, Status Code, and ErrorObject projection;
- conformance and reference workflow artefacts;
- a concrete local starting point for developers.

## Stable for v0.1.0 review

The v0.1.0 baseline is intended to stabilise:

- canonical Namespace identity;
- Auto-Schema identity and closure rules;
- Gate 1-4 admission behaviour;
- COMMIT, UPDATE, QUERY, HISTORY, DELETE, and REDACT handling;
- missing Namespace error projection;
- unavailable RENDER and migration projection;
- terminal DELETE/REDACT finality;
- destructive retry deduplication;
- adapter-local key exclusion from the canonical boundary;
- compare-and-append semantics for the included local stores.

## Public boundary

`MOPSLiteClient.execute(request)` is the canonical M-OP boundary.

`MOPSLiteClient.commit()` is a Python helper for local development and examples. It is not the canonical wire boundary.

## Known boundaries

mops-lite v0.1.0 intentionally does not provide:

- a production storage service;
- cross-process or distributed locking for `LocalJSONStore`;
- a hosted API server;
- full RENDER execution;
- target Schema Version migration execution;
- production authentication, authorisation, or key-management infrastructure.

Multi-process, multi-writer, or distributed deployments require a transactional storage adapter that provides atomic compare-and-append across every writer.

## Validation

Recommended validation commands:

```bash
python -m pip install -e ".[dev]"
python -m pytest -q
python generate_reference_workflows.py
python -m build
```

CI runs the test matrix across Python 3.9 through 3.14, regenerates reference artefacts, verifies generated files, rejects tracked junk, builds source and wheel distributions, verifies licence metadata, installs the built wheel, and imports `MOPSLiteClient`.

## Companion specification

The companion specification repository is `mopsprotocol/mops-spec`.

The accepted SDK baseline is pinned from the specification in `conformance/sdk-reference.json`. The pin records the repository, commit SHA, package version, file-level hashes, invariant expectations, and known reference boundaries.
