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
