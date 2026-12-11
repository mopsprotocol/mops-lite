# MOPS-Lite Golden Path Walkthrough

This walkthrough exercises MOPS-Lite v0.1.0 through the canonical
`MOPSLiteClient.execute(request)` boundary. It uses fixed requests and a fresh
temporary store so that reviewers can repeat the same path without inheriting
State from an earlier run.

The package under test is pinned to the released MOPS-Lite v0.1.0 commit:

`de1f3c14faa3b9235987f5625d3033703f95a017`

**Maintenance note:** This walkthrough intentionally preserves the original v0.1.0 reviewer pairing for reproducibility; for new evaluations, prefer [MOPS-Lite v0.1.1](https://github.com/mopsprotocol/mops-lite/releases/tag/v0.1.1), which corrects the v0.1.0 retrieval-time StateHash verification gap.

## Clean installation

MOPS-Lite v0.1.0 does not publish a wheel or source-distribution asset. The
`golden-path-v1` tag fixes the walkthrough and executable example reviewed
against that release. Use the commands for your platform to clone that tag,
create a new virtual environment, install the exact released SDK commit and
run the example without activating the environment.

On macOS or Linux:

```bash
git clone --branch golden-path-v1 --depth 1 https://github.com/mopsprotocol/mops-lite.git
cd mops-lite
python3 -m venv .venv
.venv/bin/python -m pip install \
  "git+https://github.com/mopsprotocol/mops-lite.git@de1f3c14faa3b9235987f5625d3033703f95a017"
.venv/bin/python examples/golden_path.py
```

On Windows PowerShell:

```powershell
git clone --branch golden-path-v1 --depth 1 https://github.com/mopsprotocol/mops-lite.git
Set-Location mops-lite
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install "git+https://github.com/mopsprotocol/mops-lite.git@de1f3c14faa3b9235987f5625d3033703f95a017"
.\.venv\Scripts\python.exe examples\golden_path.py
```

Python 3.9 or later and Git are required. The installed package is the tagged
release; the fixed repository checkout supplies only the walkthrough and
executable example.

## Governed operation path

Every operation below is submitted as a complete Request to
`MOPSLiteClient.execute(request)`:

| Step | Request | Expected result |
|---|---|---|
| 1 | `COMMIT` a communication-preference State | `OK`; StateHash and CommitID returned in `metadata` |
| 2 | `UPDATE` only `responseStyle` | `OK`; `includeTechnicalDetail` remains `true` |
| 3 | `QUERY` the Namespace | `OK`; the complete authoritative updated State is returned |
| 4 | `HISTORY` the Namespace | `OK`; exactly two ordered canonical Commit Records are returned |
| 5 | `UPDATE` with `schemaVersion: "2.0"` | `INVALID / SchemaError`; State and history remain unchanged |

The rejected UPDATE must return this complete ErrorObject:

```json
{
  "status": "INVALID",
  "error": {
    "class": "SchemaError",
    "message": "UPDATE schemaVersion must equal the active binding '1.0'"
  }
}
```

The example uses the Namespace `personal/preferences/communication`, fixed
timestamps and a temporary JSONL store. The store is removed automatically at
the end of each run.

## Verification performed

The script fails immediately if any expected result differs. It verifies that:

- the genesis Commit Record has `oldState: null`;
- the UPDATE Commit Record's `oldState` equals the COMMIT record's `newState`;
- the omitted `includeTechnicalDetail` field survives the partial UPDATE;
- QUERY returns the complete State produced by UPDATE;
- HISTORY contains the ordered COMMIT and UPDATE records and no CommitID fields;
- each StateHash recomputes from its State, Namespace and Schema Version;
- each CommitID recomputes from the corresponding complete Commit Record;
- the invalid UPDATE returns the complete expected ErrorObject; and
- complete QUERY and HISTORY responses are identical before and after rejection.

Hash recomputation uses the released reference functions in
`mops_lite.hashing`. All memory operations themselves use only the canonical
`execute(request)` boundary.

## Expected output

A successful run verifies these deterministic identifiers:

| Transition | StateHash | CommitID |
|---|---|---|
| COMMIT | `sha256:6db3f524d9d416b7d3333c20bf46036db00d948707241daacbb881325aa12835` | `sha256:fab5f3299228be50d61d93e83bd7a4c3622b31c1e938847926068a46931f0289` |
| UPDATE | `sha256:7b4f6496e86fb92f897245f07733d10ee79fba00f6c16ad40a451f095e233fda` | `sha256:05c67501c03c9305eceb244f8dd9f79be7be3df558fa9924ae7dac3e1819a668` |

A successful run prints:

```text
MOPS-Lite v0.1.0 Golden Path
COMMIT   OK  StateHash and CommitID verified
UPDATE   OK  partial State transition verified
QUERY    OK  authoritative State verified
HISTORY  OK  2 ordered Commit Records verified
REJECT   INVALID / SchemaError
UNCHANGED OK  State and history unchanged after rejection
Golden Path completed successfully
```

The script exits with a non-zero status and an assertion message if any check
fails.

## What this demonstrates

This walkthrough demonstrates MOPS-Lite v0.1.0 behaviour for:

- canonical COMMIT, UPDATE, QUERY and HISTORY requests;
- partial UPDATE semantics under an active Schema Version;
- deterministic StateHash and CommitID derivation for fixed inputs;
- auditable lineage between two accepted transitions; and
- deterministic rejection without State or history mutation.

## What this does not demonstrate

This walkthrough does not establish:

- production readiness or physical storage durability;
- multi-process or distributed concurrency;
- equivalence with an independent implementation;
- complete policy enforcement;
- RENDER execution or Schema Version projection;
- every conformance vector; or
- complete MOPS-Core conformance.

## Troubleshooting

- **`ModuleNotFoundError: No module named 'mops_lite'`:** rerun the pinned
  install command using the virtual environment's Python executable shown for
  your platform.
- **The `golden-path-v1` tag cannot be found:** confirm that the public reviewer
  tag has been published before starting. Do not substitute moving `main`; the
  original `v0.1.0` tag contains the SDK but predates this walkthrough.
- **Git is unavailable during installation:** install Git before rerunning the
  pinned command; direct installation from the release commit depends on it.
- **The Python version is rejected:** use Python 3.9 or later, as declared by
  MOPS-Lite v0.1.0.
- **The script reports that assertions are disabled:** rerun it without
  Python's `-O` or `PYTHONOPTIMIZE` option. Assertions are part of the
  verification path.
- **A local modification reports pre-existing history:** run the unmodified
  example. Its default temporary store is new for every execution.
