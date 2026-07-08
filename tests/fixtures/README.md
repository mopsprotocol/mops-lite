# MOPS-Lite Conformance Fixtures

The JSON files in this directory are copied verbatim from the canonical conformance artefacts in the `mopsprotocol/mops-spec` repository.

Unless a file expressly states otherwise, these fixtures are licensed under the Apache License, Version 2.0. See the repository `LICENSE` and `NOTICE` files.

## Provenance

Canonical source repository: `mopsprotocol/mops-spec`  
Canonical source directory: `conformance/`  
Licence: Apache-2.0

The specification repository remains the source of truth for these vectors. This SDK repository mirrors selected vectors for test execution against the reference implementation.

## Drift control

Do not hand-edit mirrored fixture files in this repository. If a vector changes, update it first in `mopsprotocol/mops-spec`, then intentionally mirror the accepted bytes into this repository and update any affected hashes, tests, and reference metadata.
