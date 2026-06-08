# WhyDidItFail

[![CI](https://github.com/Lahari99-cloud/whydiditfail/actions/workflows/ci.yml/badge.svg)](https://github.com/Lahari99-cloud/whydiditfail/actions/workflows/ci.yml)
[![Python 3.10-3.12](https://img.shields.io/badge/python-3.10--3.12-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**Deterministic evidence, replay, semantic alignment, and structural regression analysis for LLM, RAG, and agent traces.**

WhyDidItFail (WDIF) is local-first reliability infrastructure for teams that
already have trace data but need stronger answers than "open the trace viewer
and inspect it manually."

WDIF ingests OpenTelemetry and OpenInference-style evidence, preserves the
execution record, creates integrity-checked snapshots, aligns equivalent
operations across runs even when IDs change, and emits deterministic structural
diffs suitable for code review and CI artifacts.

```text
telemetry -> evidence bundle -> snapshot/replay -> semantic alignment
          -> structural EvidenceDiff -> machine-readable regression artifact
```

![WDIF evidence regression architecture](docs/assets/evidence-regression.svg)

## Why WDIF Exists

Most AI observability products are optimized for trace collection, inspection,
evaluation, and dashboards. Those are important capabilities, but they do not
by themselves establish:

- whether the captured evidence can be replayed later;
- whether an engine still produces the same diagnosis from that evidence;
- which operations are equivalent across runs with randomized IDs;
- whether execution topology changed;
- whether duplicate operations are genuinely matchable or ambiguous;
- whether a regression artifact is byte-stable enough for CI and audit use.

WDIF focuses on that evidence and regression layer.

## Core Capabilities

| Capability | Contract |
| --- | --- |
| Deterministic snapshots | `.wdif` snapshots with SHA-256 integrity and determinism manifests |
| Replay verification | Re-run diagnostics and verify original/replay equality |
| Lossless evidence model | `wdif.evidence.v2` preserves resources, scopes, events, links, status, trace state, unknown fields, and nanosecond timestamps |
| Stable operation identity | Versioned fingerprints exclude trace IDs, span IDs, timestamps, outcomes, and ephemeral instance identity |
| Semantic alignment | Deterministic matching with explicit `matched`, `baseline_only`, `candidate_only`, `ambiguous`, and `group_matched` states |
| Structural regression | `wdif.evidence-diff.v1` reports operation, topology, ordering, service, scope, attribute, event, status, and diagnostic changes |
| Local execution | Core analysis requires no hosted service and makes no model API calls |
| CI packaging | Python 3.10-3.12 matrix, wheel installation smoke tests, and OIDC-based PyPI publishing |

## Install

```bash
pip install whydiditfail
```

From source:

```bash
git clone https://github.com/Lahari99-cloud/whydiditfail.git
cd whydiditfail
python -m pip install -e .
python -m pytest -q
```

## Quick Start

Analyze a trace:

```bash
wdif analyze examples/openinference_trace.json --json
```

Capture and replay a deterministic snapshot:

```bash
wdif snapshot examples/openinference_trace.json \
  --output reports/openinference_trace.wdif \
  --json

wdif replay reports/openinference_trace.wdif --json
```

Expected replay invariants:

```json
{
  "matches_original": true,
  "snapshot_hash_valid": true,
  "determinism_manifest_valid": true,
  "diagnostic_diff": {
    "changed_count": 0
  }
}
```

![WDIF deterministic replay output](docs/assets/replay-demo.svg)

## Evidence Alignment

Semantic alignment is available through the CLI for `.wdif` snapshots and
through the Python API. It intentionally does not use timestamps, status,
errors, outputs, token counts, or diagnostics as operation identity.

```bash
wdif align reports/baseline.wdif reports/candidate.wdif \
  --output reports/alignment.json
```

```python
import json
from pathlib import Path

from wdif import EvidenceBundle, align_evidence

baseline = EvidenceBundle.from_payload(
    json.loads(Path("traces/baseline.json").read_text())
)
candidate = EvidenceBundle.from_payload(
    json.loads(Path("traces/candidate.json").read_text())
)

alignment = align_evidence(baseline, candidate)
Path("reports/alignment.json").write_bytes(alignment.canonical_bytes())
```

Indistinguishable duplicate operations are emitted as `ambiguous`; WDIF does
not use source order or timestamps to guess occurrence identity.

## Evidence Diff

```python
import json
from pathlib import Path

from wdif import EvidenceBundle, diff_evidence

baseline = EvidenceBundle.from_payload(
    json.loads(Path("traces/baseline.json").read_text())
)
candidate = EvidenceBundle.from_payload(
    json.loads(Path("traces/candidate.json").read_text())
)

diff = diff_evidence(baseline, candidate)
Path("reports/evidence-diff.json").write_bytes(diff.canonical_bytes())

print(diff.canonical_dict()["summary"])
```

Example summary:

```json
{
  "added_operations": 1,
  "removed_operations": 0,
  "ambiguous_groups": 1,
  "topology_changes": 2,
  "ordering_changes": 1,
  "value_changes": 3,
  "diagnostics_added": 0,
  "diagnostics_removed": 0,
  "diagnostics_changed": 1,
  "diagnostics_unresolved": 0,
  "total_changes": 8
}
```

![WDIF EvidenceDiff output](docs/assets/evidence-diff.svg)

Example machine-readable artifacts:

- [semantic alignment output](docs/examples/alignment-output.json)
- [EvidenceDiff output](docs/examples/evidence-diff-output.json)

## CI Regression Workflow

WDIF does not yet ship a structural-regression policy engine. CI should archive
the canonical diff and apply repository-owned acceptance logic.

```yaml
name: AI evidence regression

on: [pull_request]

jobs:
  evidence-diff:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install whydiditfail
      - run: python docs/examples/compare_ai_evidence.py
      - uses: actions/upload-artifact@v4
        with:
          name: wdif-evidence-diff
          path: reports/evidence-diff.json
```

See [Workflow Guide](docs/workflows.md) for a complete example that fails on
added operations or topology changes.

## Deterministic Guarantees

WDIF guarantees determinism within explicit versioned contracts:

- canonical JSON uses sorted keys and compact UTF-8 encoding;
- evidence hashes are SHA-256 hashes of canonical evidence;
- alignment and diff outputs carry schema and algorithm versions;
- input span ordering does not change canonical alignment or diff bytes;
- randomized trace and span IDs do not change operation fingerprints;
- missing timestamps remain missing;
- duplicate indistinguishable operations remain ambiguous;
- ordering is only `before`, `after`, `concurrent`, or `unknown`;
- timestamps describe interval ordering and never create causal relationships.

WDIF does **not** guarantee that incomplete telemetry becomes complete, that two
ambiguous operations can be paired, or that wall-clock timestamps from unrelated
clock domains are comparable.

See [Architecture](docs/architecture.md) and
[Deterministic Replay](docs/deterministic-replay.md).

## What WDIF Is Not

WDIF is not:

- a hosted trace backend;
- a dashboard or trace viewer;
- an OpenTelemetry Collector replacement;
- a prompt playground;
- a dataset or experiment manager;
- an LLM-as-judge evaluation platform;
- an automatic remediation agent;
- a causal inference engine;
- a substitute for complete instrumentation.

WDIF is designed to consume evidence exported by instrumentation and
observability systems, then produce deterministic replay and structural
regression artifacts.

## Ecosystem Position

The matrix describes primary product focus, not every feature in each project.

| Project | Primary role | Hosted/UI workflow | OTel ingestion | Evaluations and datasets | Deterministic portable evidence replay | ID-independent structural diff |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| WDIF | Local evidence and regression engine | No | Yes | No | Yes | Yes |
| LangSmith | LLM tracing, evaluation, experiments, monitoring | Yes | Integrations | Yes | Not its primary contract | Not its primary contract |
| Langfuse | Open-source LLM observability and evaluation platform | Yes/self-hosted | Yes | Yes | Not its primary contract | Not its primary contract |
| Phoenix | Open-source AI observability, evaluation, datasets, experiments | Yes/self-hosted | Yes | Yes | Not its primary contract | Not its primary contract |
| OpenTelemetry | Vendor-neutral instrumentation, collection, and export standard | No backend | Native standard | No | No | No |

References and qualification notes are maintained in
[Comparison](docs/comparison.md).

## Architecture

```text
OTLP / OpenInference
        |
        v
EvidenceBundle v2
  lossless normalized evidence
        |
        +------> deterministic snapshot and replay
        |
        v
operation fingerprints
        |
        v
semantic alignment
        |
        v
EvidenceDiff v1
  operations | topology | ordering | values | diagnostics
```

Important contracts:

- [EvidenceBundle v2](docs/evidence-v2.md)
- [Semantic alignment](docs/semantic-alignment.md)
- [EvidenceDiff v1](docs/evidence-diff.md)
- [Deterministic replay](docs/deterministic-replay.md)
- [Architecture overview](docs/architecture.md)

## Benchmark Methodology

The current benchmark is a synthetic throughput benchmark, not a claim about
production accuracy or distributed-causality correctness.

```bash
python benchmarks/synthesize.py \
  --spans 100000 \
  --output benchmarks/synthetic_100k.json

python benchmarks/run_benchmarks.py \
  --trace benchmarks/synthetic_100k.json
```

Report:

- hardware and OS;
- Python and dependency versions;
- warm or cold run status;
- input span count and shape;
- parse and analysis times separately;
- median and tail latency over repeated runs;
- peak memory when available.

Do not compare headline throughput across machines without publishing those
conditions. See [Benchmark Methodology](docs/benchmarks.md).

## Documentation

- [Documentation index](docs/README.md)
- [Architecture](docs/architecture.md)
- [Workflows](docs/workflows.md)
- [Comparison](docs/comparison.md)
- [Benchmark methodology](docs/benchmarks.md)
- [Correctness benchmark corpus](benchmarks/correctness/README.md)
- [Runnable failure case studies](docs/examples/case-studies/README.md)
- [Contribution guide](CONTRIBUTING.md)
- [Security policy](SECURITY.md)
- [Release notes](RELEASE_NOTES.md)
- [v0.2 release draft](docs/releases/v0.2.0-draft.md)

## Project Status

- `v0.1`: deterministic replay foundation
- `v0.2`: evidence model, semantic alignment, and structural EvidenceDiff
- `v0.3`: reliability memory, after the v0.2 contracts stabilize
- `v1.0`: stable evidence and compatibility contract

The current codebase has 92 tests covering deterministic replay, evidence
preservation, randomized-ID alignment, ambiguity handling, structural topology
diffs, ordering uncertainty, diagnostic remapping, packaging, and release
validation.

## Contributing

Infrastructure changes must preserve deterministic output or intentionally
version the affected contract. Read [CONTRIBUTING.md](CONTRIBUTING.md) before
opening a pull request.

```bash
python -m pytest -q
python -m compileall wdif tests
python -m build
python -m twine check dist/*
```

## License

MIT. See [LICENSE](LICENSE).
