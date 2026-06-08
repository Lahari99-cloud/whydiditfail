from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wdif.alignment import align_evidence
from wdif.evidence import EvidenceBundle
from wdif.evidence_diff import diff_evidence
from wdif.replay import EvidenceSnapshotEngine, ReplayEngine


def _doc(doc_id: str, text: str, score: float) -> dict[str, Any]:
    return {"id": doc_id, "text": text, "score": score}


def _span(
    span_id: str,
    name: str,
    span_kind: str,
    operation: str,
    *,
    trace_id: str,
    parent_id: str | None = None,
    service: str = "wdif-demo",
    tool_name: str | None = None,
    input_data: dict[str, Any] | None = None,
    output_data: dict[str, Any] | None = None,
    attributes: dict[str, Any] | None = None,
    start_ms: int = 0,
    end_ms: int = 1,
) -> dict[str, Any]:
    identity = {"gen_ai.tool.name": tool_name} if tool_name else {}
    return {
        "trace_id": trace_id,
        "id": span_id,
        "parent_id": parent_id,
        "name": name,
        "kind": "INTERNAL",
        "start_time_ms": start_ms,
        "end_time_ms": end_ms,
        "start_time_unix_nano": start_ms * 1_000_000,
        "end_time_unix_nano": end_ms * 1_000_000,
        "resource": {
            "attributes": {
                "service.namespace": "launch-demo",
                "service.name": service,
            }
        },
        "instrumentation_scope": {
            "name": "wdif.launch-demo",
            "version": "1.0",
        },
        "attributes": {
            "openinference.span.kind": span_kind,
            "gen_ai.operation.name": operation,
            **identity,
            **(attributes or {}),
        },
        **({"input": input_data} if input_data else {}),
        **({"output": output_data} if output_data else {}),
    }


def baseline_trace() -> dict[str, Any]:
    documents = [
        _doc("refund-policy", "Refund Policy states grounded answers require retrieved evidence.", 0.92),
        _doc("order-ledger", "Order Ledger confirms order A100 was delivered.", 0.88),
        _doc("payment-state", "Payment State confirms the payment capture succeeded.", 0.84),
        _doc("support-macro", "Support Macro says cite the refund policy and order ledger.", 0.81),
        _doc("risk-note", "Risk Note says do not answer if retrieval is empty.", 0.78),
    ]
    return {
        "spans": [
            _span(
                "base-root",
                "support.agent",
                "CHAIN",
                "rag_workflow",
                trace_id="launch-baseline",
                service="orchestrator",
                start_ms=0,
                end_ms=140,
            ),
            _span(
                "base-retrieve",
                "knowledge.retrieve",
                "RETRIEVER",
                "retrieval",
                trace_id="launch-baseline",
                parent_id="base-root",
                service="retrieval-api",
                input_data={"query": "Can customer A100 receive a refund?"},
                output_data={"documents": documents},
                attributes={"retrieval.result_count": 5, "vector.index": "support-prod-v41"},
                start_ms=5,
                end_ms=35,
            ),
            _span(
                "base-tool",
                "order.lookup",
                "TOOL",
                "execute_tool",
                trace_id="launch-baseline",
                parent_id="base-root",
                service="orders-api",
                tool_name="order_lookup",
                input_data={"order_id": "A100"},
                output_data={"status": "delivered", "payment": "captured"},
                start_ms=40,
                end_ms=62,
            ),
            _span(
                "base-answer",
                "answer.generate",
                "LLM",
                "chat",
                trace_id="launch-baseline",
                parent_id="base-root",
                service="generation-api",
                input_data={"value": "Use refund-policy, order-ledger, and payment-state."},
                output_data={
                    "value": (
                        "Refund Policy and Order Ledger evidence support a grounded response: "
                        "order A100 was delivered, payment capture succeeded, and the customer "
                        "can receive the documented refund path with cited evidence."
                    )
                },
                start_ms=70,
                end_ms=135,
            ),
        ]
    }


def candidate_trace() -> dict[str, Any]:
    unsupported_answer = (
        "AcmePremiumCustomer A100 qualifies for an immediate PlatinumRetentionCredit, "
        "a manual TreasuryOverride, and a SameDayWireRefund even though no retrieved "
        "RefundPolicy, OrderLedger, or PaymentState evidence was available for grounding."
    )
    return {
        "spans": [
            _span(
                "cand-root",
                "support.agent",
                "CHAIN",
                "rag_workflow",
                trace_id="launch-candidate",
                service="orchestrator",
                start_ms=0,
                end_ms=250,
            ),
            _span(
                "cand-retrieve",
                "knowledge.retrieve",
                "RETRIEVER",
                "retrieval",
                trace_id="launch-candidate",
                parent_id="cand-root",
                service="retrieval-api",
                input_data={"query": "Can customer A100 receive a refund?"},
                output_data={"documents": []},
                attributes={"retrieval.result_count": 0, "vector.index": "support-prod-v42"},
                start_ms=5,
                end_ms=35,
            ),
            _span(
                "cand-retry-1",
                "order.lookup.retry",
                "TOOL",
                "execute_tool",
                trace_id="launch-candidate",
                parent_id="cand-root",
                service="orders-api",
                tool_name="order_lookup_retry",
                input_data={"order_id": "A100"},
                output_data={"error": "timeout"},
                attributes={"exception.type": "TimeoutError"},
                start_ms=38,
                end_ms=72,
            ),
            _span(
                "cand-retry-2",
                "order.lookup.retry",
                "TOOL",
                "execute_tool",
                trace_id="launch-candidate",
                parent_id="cand-retry-1",
                service="orders-api",
                tool_name="order_lookup_retry",
                input_data={"order_id": "A100"},
                output_data={"error": "timeout"},
                attributes={"exception.type": "TimeoutError"},
                start_ms=75,
                end_ms=112,
            ),
            _span(
                "cand-retry-3",
                "order.lookup.retry",
                "TOOL",
                "execute_tool",
                trace_id="launch-candidate",
                parent_id="cand-retry-2",
                service="orders-api",
                tool_name="order_lookup_retry",
                input_data={"order_id": "A100"},
                output_data={"error": "timeout"},
                attributes={"exception.type": "TimeoutError"},
                start_ms=115,
                end_ms=152,
            ),
            _span(
                "cand-tool",
                "order.lookup",
                "TOOL",
                "execute_tool",
                trace_id="launch-candidate",
                parent_id="cand-retry-3",
                service="orders-api",
                tool_name="order_lookup",
                input_data={"order_id": "A100"},
                output_data={"error": "upstream exhausted"},
                attributes={"exception.type": "RetryExhausted"},
                start_ms=155,
                end_ms=180,
            ),
            _span(
                "cand-answer",
                "answer.generate",
                "LLM",
                "chat",
                trace_id="launch-candidate",
                parent_id="cand-tool",
                service="generation-api",
                input_data={"value": "Answer from the available context."},
                output_data={"value": unsupported_answer},
                start_ms=190,
                end_ms=245,
            ),
        ]
    }


def _save_snapshot(trace_path: Path, snapshot_path: Path, snapshot_id: str) -> None:
    snapshot = EvidenceSnapshotEngine().capture_trace_file(trace_path)
    snapshot.snapshot_id = snapshot_id
    snapshot.created_at_ms = 0
    snapshot.trace_source = f"demo/traces/{trace_path.name}"
    snapshot.determinism_manifest["component_versions"] = {
        "fixture": "wdif.launch-demo.v1"
    }
    snapshot.snapshot_hash = snapshot.compute_hash()
    EvidenceSnapshotEngine.save_snapshot(snapshot, snapshot_path)


def _normalized_replay(snapshot_path: Path) -> dict[str, Any]:
    result = ReplayEngine().replay(EvidenceSnapshotEngine.load_snapshot(snapshot_path))
    data = result.to_dict()
    data["replay_duration_ms"] = 0
    data["diagnostic_diff"]["determinism_manifest"] = {
        "valid": result.determinism_manifest_valid
    }
    return data


def generate(root: Path = Path("demo")) -> None:
    root.mkdir(parents=True, exist_ok=True)
    traces = root / "traces"
    traces.mkdir(parents=True, exist_ok=True)
    baseline_trace_path = traces / "baseline.json"
    candidate_trace_path = traces / "candidate.json"
    baseline_trace_path.write_text(
        json.dumps(baseline_trace(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    candidate_trace_path.write_text(
        json.dumps(candidate_trace(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    baseline_snapshot = root / "baseline.wdif"
    candidate_snapshot = root / "candidate.wdif"
    _save_snapshot(baseline_trace_path, baseline_snapshot, "launch-demo:baseline")
    _save_snapshot(candidate_trace_path, candidate_snapshot, "launch-demo:candidate")

    baseline_bundle = EvidenceBundle.from_payload(baseline_trace())
    candidate_bundle = EvidenceBundle.from_payload(candidate_trace())
    baseline_replay = _normalized_replay(baseline_snapshot)
    candidate_replay = _normalized_replay(candidate_snapshot)
    alignment = align_evidence(baseline_bundle, candidate_bundle)
    evidence_diff = diff_evidence(
        baseline_bundle,
        candidate_bundle,
        baseline_diagnostics=baseline_replay["replay_diagnostics"],
        candidate_diagnostics=candidate_replay["replay_diagnostics"],
    )

    (root / "expected_alignment.json").write_bytes(alignment.canonical_bytes())
    (root / "expected_diff.json").write_bytes(evidence_diff.canonical_bytes())
    _write_json(root / "expected_replay_baseline.json", baseline_replay)
    _write_json(root / "expected_replay_candidate.json", candidate_replay)
    (root / "expected_output_examples.md").write_text(
        expected_output_examples(root),
        encoding="utf-8",
    )
    (root / "terminal_demo.sh").write_text(terminal_demo_script(), encoding="utf-8")
    (root / "narration.md").write_text(narration_script(), encoding="utf-8")
    (root / "README.md").write_text(readme(), encoding="utf-8")


def _write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def expected_output_examples(root: Path) -> str:
    baseline_replay = _normalized_replay(root / "baseline.wdif")
    candidate_replay = _normalized_replay(root / "candidate.wdif")
    alignment = json.loads((root / "expected_alignment.json").read_text(encoding="utf-8"))
    evidence_diff = json.loads((root / "expected_diff.json").read_text(encoding="utf-8"))
    return f"""# Expected CLI Output Examples

## `wdif replay baseline.wdif`

```text
Snapshot ID: launch-demo:baseline
Hash valid: True
Manifest valid: True
Replay status: MATCH
Diff count: {baseline_replay["diagnostic_diff"]["changed_count"]}
```

## `wdif replay candidate.wdif`

```text
Snapshot ID: launch-demo:candidate
Hash valid: True
Manifest valid: True
Replay status: MATCH
Diff count: {candidate_replay["diagnostic_diff"]["changed_count"]}
Diagnostics: {", ".join(item["failure_type"] for item in candidate_replay["replay_diagnostics"])}
```

## `wdif align baseline.wdif candidate.wdif`

```text
candidate_only: {alignment["summary"].get("candidate_only", 0)}
matched: {alignment["summary"].get("matched", 0)}
```

## `wdif diff baseline.wdif candidate.wdif --evidence`

```text
added_operations: {evidence_diff["summary"]["added_operations"]}
topology_changes: {evidence_diff["summary"]["topology_changes"]}
value_changes: {evidence_diff["summary"]["value_changes"]}
diagnostics_added: {evidence_diff["summary"]["diagnostics_added"]}
total_changes: {evidence_diff["summary"]["total_changes"]}
```
"""


def terminal_demo_script() -> str:
    return """#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
WDIF_CMD="${WDIF_CMD:-wdif}"

clear
echo "$ wdif replay baseline.wdif"
$WDIF_CMD replay baseline.wdif
sleep 1

echo
echo "$ wdif replay candidate.wdif"
$WDIF_CMD replay candidate.wdif
sleep 1

echo
echo "$ wdif align baseline.wdif candidate.wdif"
$WDIF_CMD align baseline.wdif candidate.wdif
sleep 1

echo
echo "$ wdif diff baseline.wdif candidate.wdif --evidence"
$WDIF_CMD diff baseline.wdif candidate.wdif --evidence
"""


def narration_script() -> str:
    return """# 90-Second Launch Demo Narration

0:00 - 0:10
This is WhyDidItFail: deterministic replay and structural regression analysis
for AI traces. We start with a known-good RAG agent snapshot.

0:10 - 0:25
`wdif replay baseline.wdif` verifies that the original evidence still produces
the same diagnostics. The baseline is clean: retrieval returns five documents,
the order lookup succeeds, and the final answer is grounded.

0:25 - 0:40
Now replay the candidate. The snapshot is still deterministic, so we can trust
the comparison. But the candidate now has retrieval miss, tool failures, and an
unsupported downstream answer.

0:40 - 1:00
`wdif align baseline.wdif candidate.wdif` matches equivalent operations even
though trace IDs and span IDs changed. The RAG root, retriever, final tool call,
and answer are aligned semantically. The retry chain is new candidate-only
structure.

1:00 - 1:20
`wdif diff baseline.wdif candidate.wdif --evidence` shows the regression
artifact: added retry operations, parent-child topology changes, value changes,
new diagnostics, and deterministic machine-readable output for CI.

1:20 - 1:30
The point is simple: replay proves the evidence is stable, alignment tells us
which operations are comparable, and EvidenceDiff shows exactly what changed in
the execution structure.
"""


def readme() -> str:
    return """# WDIF 90-Second Launch Demo

This demo shows deterministic replay, semantic alignment, and structural
EvidenceDiff on a realistic RAG agent regression.

## Files

```text
demo/
|-- baseline.wdif
|-- candidate.wdif
|-- expected_alignment.json
|-- expected_diff.json
|-- README.md
|-- terminal_demo.sh
|-- narration.md
`-- traces/
    |-- baseline.json
    `-- candidate.json
```

The baseline trace has retrieval returning five documents, a successful order
tool call, and a grounded answer. The candidate trace has empty retrieval,
a retry chain, changed topology, failed tool evidence, and an unsupported
downstream answer.

## Exact Commands

```bash
wdif replay baseline.wdif
wdif replay candidate.wdif
wdif align baseline.wdif candidate.wdif
wdif diff baseline.wdif candidate.wdif --evidence
```

Machine-readable artifacts:

- `expected_alignment.json`
- `expected_diff.json`
- `expected_replay_baseline.json`
- `expected_replay_candidate.json`

## Record With Asciinema

From the repository root:

```bash
asciinema rec demo.cast -c "bash demo/terminal_demo.sh"
```

If `wdif` is not installed on PATH:

```bash
WDIF_CMD="python -m wdif.cli" asciinema rec demo.cast -c "bash demo/terminal_demo.sh"
```

## Regenerate Fixtures

```bash
python demo/generate_demo.py
```

Expected output excerpts are in `expected_output_examples.md`.
"""


if __name__ == "__main__":
    generate()
