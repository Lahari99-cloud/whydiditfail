# Workflow Guide

## Deterministic Replay

```bash
wdif snapshot examples/openinference_trace.json \
  --output reports/openinference_trace.wdif \
  --json

wdif replay reports/openinference_trace.wdif --json
```

A trustworthy replay requires valid snapshot and manifest hashes, matching
diagnostics, and a zero diagnostic diff.

## Semantic Alignment

For snapshots:

```bash
wdif align reports/baseline.wdif reports/candidate.wdif \
  --output reports/alignment.json
```

For direct library integration:

```python
import json
from pathlib import Path

from wdif import EvidenceBundle, align_evidence


def load(path: str) -> EvidenceBundle:
    return EvidenceBundle.from_payload(
        json.loads(Path(path).read_text(encoding="utf-8"))
    )


result = align_evidence(
    load("traces/baseline.json"),
    load("traces/candidate.json"),
)
Path("reports/alignment.json").write_bytes(result.canonical_bytes())
```

Inspect `result.canonical_dict()["summary"]` for counts by alignment
classification.

## Structural Evidence Diff

For snapshots:

```bash
wdif diff reports/baseline.wdif reports/candidate.wdif \
  --evidence \
  --output reports/evidence-diff.json
```

Without `--evidence`, `wdif diff` preserves the v0.1 diagnostic-only snapshot
comparison contract.

```python
from wdif import diff_evidence

diff = diff_evidence(
    load("traces/baseline.json"),
    load("traces/candidate.json"),
)
Path("reports/evidence-diff.json").write_bytes(diff.canonical_bytes())
```

The output includes version tags, complete alignment records, operations,
topology changes, ordering changes, value changes, diagnostic changes, and
summary counts.

## Repository-Owned CI Gate

WDIF intentionally does not yet define a universal structural policy. Teams
should decide which changes are acceptable.

```python
# docs/examples/compare_ai_evidence.py
import json
from pathlib import Path

from wdif import EvidenceBundle, diff_evidence


def load(path: str) -> EvidenceBundle:
    return EvidenceBundle.from_payload(
        json.loads(Path(path).read_text(encoding="utf-8"))
    )


diff = diff_evidence(
    load("traces/baseline.json"),
    load("traces/candidate.json"),
)
payload = diff.canonical_dict()

output = Path("reports/evidence-diff.json")
output.parent.mkdir(parents=True, exist_ok=True)
output.write_bytes(diff.canonical_bytes())

summary = payload["summary"]
blocked = (
    summary["added_operations"] > 0
    or summary["topology_changes"] > 0
    or summary["diagnostics_added"] > 0
)
raise SystemExit(1 if blocked else 0)
```

The checked-in version is
[docs/examples/compare_ai_evidence.py](examples/compare_ai_evidence.py).

Archive the canonical JSON even when the gate passes. It is the review and
audit artifact.

## Diagnostic Remapping

Pass existing diagnostic dictionaries to `diff_evidence`:

```python
diff = diff_evidence(
    baseline,
    candidate,
    baseline_diagnostics=baseline_diagnostics,
    candidate_diagnostics=candidate_diagnostics,
)
```

Diagnostics attached to unique aligned operations are compared by stable
operation key. Diagnostics attached to ambiguous or unaligned operations remain
explicitly unresolved.
