# Contributing to MOPS-Lite

MOPS-Lite is a reference implementation of the MOPS-Lite profile. Changes must preserve deterministic behaviour and remain traceable to the MOPS specification and checked-in conformance artefacts.

The repository is licensed under the Apache License 2.0. Unless explicitly stated otherwise, contributions intentionally submitted for inclusion are provided under the same licence, consistent with Section 5 of `LICENSE`.

## Contribution principles

Good contributions to the v0.1.x SDK line are:

- narrow and reviewable;
- backed by tests where behaviour changes;
- consistent with the MOPS v1.0-rc4 specification and conformance vectors;
- clear about whether they affect runtime behaviour, packaging, examples, or documentation only.

## Public boundary discipline

`MOPSLiteClient.execute(request)` is the canonical M-OP boundary.

`MOPSLiteClient.commit()` is a helper for local Python usage. Do not treat helper convenience as a replacement for the canonical closed Request grammar.

Adapter diagnostics must not leak into the canonical M-OP boundary.

## Development setup

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m pytest -q
```

On Windows PowerShell, activate the environment with `.venv\Scripts\Activate.ps1`.

## Required checks

Before opening or updating a pull request:

```bash
python -m pytest -q
python generate_reference_workflows.py
git diff --exit-code -- tests/vectors_client.json tests/reference_data/reference-artifacts.json tests/reference_data/mops.db.jsonl
python -m build
```

Do not commit virtual environments, Python caches, local databases, editor settings, build output, or generated scratch files.

## Canonical-contract changes

Changes affecting any of the following require explicit contract review:

- Canonical Normal Form;
- StateHash scope;
- canonical Commit Record fields;
- CommitID derivation;
- schemaVersion grammar;
- validation Gates 1-4;
- adapter-envelope separation;
- checked-in conformance vectors or reference artefacts.

A contract-changing pull request must update the relevant documentation and tests. Reference artefacts must be regenerated through `generate_reference_workflows.py`; do not hand-edit generated hashes or CommitIDs.

## Pull request expectations

A PR should describe:

- what changed;
- why the change is needed;
- whether runtime behaviour changed;
- which tests or generation commands were run;
- whether conformance vectors or reference artefacts changed;
- whether the companion specification pin will need to be updated after merge.

Runtime behaviour changes require extra care because the specification pins a specific SDK baseline. If a merged SDK change alters the accepted contract, the companion specification repository must update `conformance/sdk-reference.json` and any affected generated or conformance artefacts.

Documentation-only changes should state that no runtime behaviour, tests, vectors, package metadata, or public APIs changed.

## Commit and pull request scope

Keep commits focused and use descriptive imperative commit messages. Pull requests must explain behavioural and compatibility impact, including storage-format changes where relevant.
