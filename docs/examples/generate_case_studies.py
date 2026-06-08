from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from wdif import EvidenceBundle, align_evidence, diff_evidence
from wdif.replay import EvidenceSnapshotEngine, ReplayEngine

CASE_STUDY_SCHEMA_VERSION = "wdif.case-study.v1"
DEFAULT_SEED = 20260608


@dataclass(frozen=True)
class Operation:
    logical_id: str
    name: str
    span_type: str
    operation: str
    parent: str | None = None
    service: str = "agent-runtime"
    kind: str = "INTERNAL"
    identity: dict[str, Any] = field(default_factory=dict)
    attributes: dict[str, Any] = field(default_factory=dict)
    input: dict[str, Any] = field(default_factory=dict)
    output: dict[str, Any] = field(default_factory=dict)
    status: dict[str, Any] | None = None
    links: tuple[str, ...] = ()
    events: tuple[dict[str, Any], ...] = ()
    start_ns: int = 0
    end_ns: int = 1_000_000


@dataclass(frozen=True)
class CaseStudy:
    slug: str
    title: str
    summary: str
    failure: str
    baseline: tuple[Operation, ...]
    candidate: tuple[Operation, ...]
    ci_policy: dict[str, int]


def _operation(
    logical_id: str,
    name: str,
    span_type: str,
    operation: str,
    **kwargs: Any,
) -> Operation:
    return Operation(logical_id, name, span_type, operation, **kwargs)


def _cases() -> tuple[CaseStudy, ...]:
    return (
        CaseStudy(
            slug="rag-retrieval-regression",
            title="RAG Retrieval Regression",
            summary="A healthy support-answer pipeline begins returning no documents after an index deployment.",
            failure="The retriever remains structurally aligned, but its evidence changes from five documents to an empty result set.",
            baseline=(
                _operation("root", "support.rag", "CHAIN", "rag", start_ns=0, end_ns=90_000_000),
                _operation(
                    "retrieve",
                    "knowledge.search",
                    "RETRIEVER",
                    "retrieval",
                    parent="root",
                    service="retrieval-api",
                    output={"documents": [{"id": "policy-17"}, {"id": "policy-22"}]},
                    attributes={"retrieval.result_count": 2, "vector.index": "support-v42"},
                    start_ns=5_000_000,
                    end_ns=30_000_000,
                ),
                _operation(
                    "answer",
                    "answer.generate",
                    "LLM",
                    "chat",
                    parent="root",
                    service="generation-api",
                    input={"value": "Use policy-17 and policy-22."},
                    output={"value": "Refunds are available within 30 days."},
                    start_ns=35_000_000,
                    end_ns=85_000_000,
                ),
            ),
            candidate=(
                _operation("root", "support.rag", "CHAIN", "rag", start_ns=0, end_ns=92_000_000),
                _operation(
                    "retrieve",
                    "knowledge.search",
                    "RETRIEVER",
                    "retrieval",
                    parent="root",
                    service="retrieval-api",
                    output={"documents": []},
                    attributes={"retrieval.result_count": 0, "vector.index": "support-v43"},
                    start_ns=5_000_000,
                    end_ns=32_000_000,
                ),
                _operation(
                    "answer",
                    "answer.generate",
                    "LLM",
                    "chat",
                    parent="root",
                    service="generation-api",
                    input={"value": "Answer from available context."},
                    output={"value": "Refund timing depends on the account."},
                    start_ns=36_000_000,
                    end_ns=88_000_000,
                ),
            ),
            ci_policy={"value_changes": 1, "diagnostics_added": 1},
        ),
        CaseStudy(
            slug="tool-retry-storm",
            title="Tool Retry Storm",
            summary="A payment lookup changes from one successful call to four indistinguishable attempts.",
            failure="WDIF preserves the one-to-many retry group instead of inventing pairwise identities.",
            baseline=(
                _operation("root", "billing.agent", "AGENT", "invoke_agent"),
                _operation(
                    "lookup",
                    "payment.lookup",
                    "TOOL",
                    "execute_tool",
                    parent="root",
                    identity={"gen_ai.tool.name": "payment_lookup"},
                    input={"invoice_id": "inv-204"},
                    output={"state": "paid"},
                    start_ns=5_000_000,
                    end_ns=20_000_000,
                ),
            ),
            candidate=(
                _operation("root", "billing.agent", "AGENT", "invoke_agent"),
                *tuple(
                    _operation(
                        f"lookup_{index}",
                        "payment.lookup",
                        "TOOL",
                        "execute_tool",
                        parent="root",
                        identity={"gen_ai.tool.name": "payment_lookup"},
                        input={"invoice_id": "inv-204"},
                        output={"error": "deadline exceeded"},
                        status={"code": "ERROR", "message": "deadline exceeded"},
                        start_ns=5_000_000 + index * 20_000_000,
                        end_ns=20_000_000 + index * 20_000_000,
                    )
                    for index in range(1, 5)
                ),
            ),
            ci_policy={"ambiguous_groups": 1, "diagnostics_added": 1},
        ),
        CaseStudy(
            slug="broken-mcp-workflow",
            title="Broken MCP Workflow",
            summary="An MCP client initializes and lists tools, but the final tool call fails after a server upgrade.",
            failure="The call operation aligns across runs while status, events, and output evidence expose the protocol failure.",
            baseline=(
                _operation("root", "mcp.workflow", "AGENT", "invoke_agent"),
                _operation("init", "mcp.initialize", "TOOL", "execute_tool", parent="root", service="mcp-client", identity={"gen_ai.tool.name": "mcp.initialize"}, output={"protocol": "2025-03-26"}),
                _operation("list", "mcp.tools.list", "TOOL", "execute_tool", parent="root", service="mcp-client", identity={"gen_ai.tool.name": "mcp.tools.list"}, output={"tools": ["search_docs"]}),
                _operation("call", "mcp.tools.call", "TOOL", "execute_tool", parent="root", service="mcp-client", identity={"gen_ai.tool.name": "search_docs"}, output={"content": [{"type": "text", "text": "result"}]}),
            ),
            candidate=(
                _operation("root", "mcp.workflow", "AGENT", "invoke_agent"),
                _operation("init", "mcp.initialize", "TOOL", "execute_tool", parent="root", service="mcp-client", identity={"gen_ai.tool.name": "mcp.initialize"}, output={"protocol": "2025-03-26"}),
                _operation("list", "mcp.tools.list", "TOOL", "execute_tool", parent="root", service="mcp-client", identity={"gen_ai.tool.name": "mcp.tools.list"}, output={"tools": ["search_docs"]}),
                _operation(
                    "call",
                    "mcp.tools.call",
                    "TOOL",
                    "execute_tool",
                    parent="root",
                    service="mcp-client",
                    identity={"gen_ai.tool.name": "search_docs"},
                    output={"error": "Invalid params: query must be an object"},
                    status={"code": "ERROR", "message": "JSON-RPC -32602"},
                    events=({"name": "mcp.protocol_error", "attributes": {"code": -32602}},),
                ),
            ),
            ci_policy={"value_changes": 1, "diagnostics_added": 1},
        ),
        CaseStudy(
            slug="agent-loop",
            title="Agent Loop",
            summary="A research agent repeats the same search action instead of terminating after observation.",
            failure="Repeated operations become an ambiguity-aware group and replay adds an AGENT_LOOP diagnostic.",
            baseline=(
                _operation("root", "research.agent", "AGENT", "invoke_agent"),
                _operation("search", "web.search", "TOOL", "execute_tool", parent="root", identity={"gen_ai.tool.name": "web_search"}, input={"query": "WDIF release"}, output={"results": 3}),
                _operation("answer", "research.answer", "LLM", "chat", parent="root", output={"value": "The release is ready."}),
            ),
            candidate=(
                _operation("root", "research.agent", "AGENT", "invoke_agent"),
                *tuple(
                    _operation(
                        f"search_{index}",
                        "web.search",
                        "TOOL",
                        "execute_tool",
                        parent="root",
                        identity={"gen_ai.tool.name": "web_search"},
                        input={"query": "WDIF release"},
                        output={"results": 3},
                        start_ns=index * 10_000_000,
                        end_ns=index * 10_000_000 + 8_000_000,
                    )
                    for index in range(1, 6)
                ),
            ),
            ci_policy={"ambiguous_groups": 1, "removed_operations": 1, "diagnostics_added": 1},
        ),
        CaseStudy(
            slug="context-explosion",
            title="Context Explosion",
            summary="A prompt assembly change expands a concise request into a massive repeated context.",
            failure="Operation identity remains stable because input content is not identity, while replay diagnoses context stuffing.",
            baseline=(
                _operation("root", "assistant.request", "CHAIN", "chain"),
                _operation("llm", "assistant.generate", "LLM", "chat", parent="root", input={"value": "Summarize the incident in five bullets."}, output={"value": "Five concise bullets."}),
            ),
            candidate=(
                _operation("root", "assistant.request", "CHAIN", "chain"),
                _operation(
                    "llm",
                    "assistant.generate",
                    "LLM",
                    "chat",
                    parent="root",
                    input={"value": "token " * 12000},
                    output={"value": "The response was truncated."},
                    attributes={"gen_ai.usage.input_tokens": 12000},
                ),
            ),
            ci_policy={"value_changes": 1, "diagnostics_added": 1},
        ),
        CaseStudy(
            slug="missing-tool-response",
            title="Missing Tool Response",
            summary="A shipping tool span completes without response evidence, leaving the agent unable to continue.",
            failure="The aligned tool loses output evidence and the downstream answer operation disappears.",
            baseline=(
                _operation("root", "shipping.agent", "AGENT", "invoke_agent"),
                _operation("tool", "shipment.lookup", "TOOL", "execute_tool", parent="root", identity={"gen_ai.tool.name": "shipment_lookup"}, output={"eta": "2026-06-10"}),
                _operation("answer", "shipping.answer", "LLM", "chat", parent="root", output={"value": "Delivery is expected June 10."}),
            ),
            candidate=(
                _operation("root", "shipping.agent", "AGENT", "invoke_agent"),
                _operation("tool", "shipment.lookup", "TOOL", "execute_tool", parent="root", identity={"gen_ai.tool.name": "shipment_lookup"}, events=({"name": "stream.closed", "attributes": {"response_received": False}},)),
            ),
            ci_policy={"removed_operations": 1, "value_changes": 1},
        ),
        CaseStudy(
            slug="hallucination-cascade",
            title="Hallucination Cascade",
            summary="An empty retrieval result feeds an unsupported answer that is then summarized as fact.",
            failure="WDIF shows value changes across retrieval and generation plus a newly added summarizer operation.",
            baseline=(
                _operation("root", "compliance.rag", "CHAIN", "rag"),
                _operation("retrieve", "policy.search", "RETRIEVER", "retrieval", parent="root", output={"documents": [{"id": "sec-19", "text": "Escalate within 24 hours."}]}),
                _operation("answer", "policy.answer", "LLM", "chat", parent="root", input={"value": "SEC-19: escalate within 24 hours."}, output={"value": "Escalate within 24 hours."}),
            ),
            candidate=(
                _operation("root", "compliance.rag", "CHAIN", "rag"),
                _operation("retrieve", "policy.search", "RETRIEVER", "retrieval", parent="root", output={"documents": []}),
                _operation("answer", "policy.answer", "LLM", "chat", parent="root", input={"value": "No retrieved policy."}, output={"value": "Escalation is optional for 72 hours."}),
                _operation("summarize", "executive.summary", "LLM", "chat", parent="root", output={"value": "Policy allows a 72-hour delay."}),
            ),
            ci_policy={"added_operations": 1, "value_changes": 1, "diagnostics_added": 1},
        ),
        CaseStudy(
            slug="malformed-tool-schema",
            title="Malformed Tool Schema",
            summary="A deployment changes a tool argument from an object to a string and the provider rejects the call.",
            failure="The operation aligns by stable tool identity while input, status, output, and error events change.",
            baseline=(
                _operation("root", "crm.agent", "AGENT", "invoke_agent"),
                _operation("tool", "crm.customer.lookup", "TOOL", "execute_tool", parent="root", identity={"gen_ai.tool.name": "customer_lookup"}, input={"customer": {"id": "cus-7"}}, output={"name": "Ada"}),
            ),
            candidate=(
                _operation("root", "crm.agent", "AGENT", "invoke_agent"),
                _operation(
                    "tool",
                    "crm.customer.lookup",
                    "TOOL",
                    "execute_tool",
                    parent="root",
                    identity={"gen_ai.tool.name": "customer_lookup"},
                    input={"customer": "cus-7"},
                    output={"error": "customer must be object"},
                    status={"code": "ERROR", "message": "schema validation failed"},
                    events=({"name": "exception", "attributes": {"exception.type": "ValidationError"}},),
                ),
            ),
            ci_policy={"value_changes": 1, "diagnostics_added": 1},
        ),
        CaseStudy(
            slug="retrieval-drift",
            title="Retrieval Drift",
            summary="A corpus refresh keeps retrieval healthy by count but silently changes the document set and rank order.",
            failure="The retriever aligns, but index metadata and returned evidence drift without any ID-based noise.",
            baseline=(
                _operation("root", "legal.rag", "CHAIN", "rag"),
                _operation("retrieve", "legal.search", "RETRIEVER", "retrieval", parent="root", attributes={"vector.index": "legal-v8", "retrieval.result_count": 3}, output={"documents": [{"id": "contract-4"}, {"id": "contract-7"}, {"id": "contract-9"}]}),
                _operation("answer", "legal.answer", "LLM", "chat", parent="root", output={"value": "Clause 4 controls termination."}),
            ),
            candidate=(
                _operation("root", "legal.rag", "CHAIN", "rag"),
                _operation("retrieve", "legal.search", "RETRIEVER", "retrieval", parent="root", attributes={"vector.index": "legal-v9", "retrieval.result_count": 3}, output={"documents": [{"id": "contract-18"}, {"id": "contract-9"}, {"id": "contract-22"}]}),
                _operation("answer", "legal.answer", "LLM", "chat", parent="root", output={"value": "Clause 18 controls termination."}),
            ),
            ci_policy={"value_changes": 1},
        ),
        CaseStudy(
            slug="service-dependency-failure",
            title="Service Dependency Failure",
            summary="A model gateway dependency fails and propagates errors through the orchestrator response path.",
            failure="Service-local operations remain alignable while status and event evidence identify the failed dependency.",
            baseline=(
                _operation("root", "assistant.request", "CHAIN", "chain", service="orchestrator"),
                _operation("gateway", "model.gateway", "TOOL", "execute_tool", parent="root", service="model-gateway", identity={"gen_ai.tool.name": "model_gateway"}, output={"model": "reasoning-large", "status": 200}),
                _operation("answer", "assistant.answer", "LLM", "chat", parent="root", service="orchestrator", output={"value": "Request completed."}),
            ),
            candidate=(
                _operation("root", "assistant.request", "CHAIN", "chain", service="orchestrator"),
                _operation(
                    "gateway",
                    "model.gateway",
                    "TOOL",
                    "execute_tool",
                    parent="root",
                    service="model-gateway",
                    identity={"gen_ai.tool.name": "model_gateway"},
                    output={"error": "upstream unavailable", "status": 503},
                    status={"code": "ERROR", "message": "upstream unavailable"},
                    events=({"name": "dependency.failure", "attributes": {"dependency": "model-provider", "http.status_code": 503}},),
                ),
                _operation("answer", "assistant.answer", "LLM", "chat", parent="root", service="orchestrator", output={"error": "generation unavailable"}, status={"code": "ERROR", "message": "dependency failure"}),
            ),
            ci_policy={"value_changes": 1, "diagnostics_added": 1},
        ),
    )


def _stable_hex(seed: int, slug: str, side: str, logical_id: str, length: int) -> str:
    value = f"{seed}:{slug}:{side}:{logical_id}".encode("utf-8")
    return hashlib.sha256(value).hexdigest()[:length]


def _render_trace(
    case: CaseStudy,
    side: str,
    operations: tuple[Operation, ...],
    seed: int,
) -> dict[str, Any]:
    trace_id = _stable_hex(seed, case.slug, side, "trace", 32)
    ids = {
        item.logical_id: _stable_hex(seed, case.slug, side, item.logical_id, 16)
        for item in operations
    }
    spans = []
    for item in operations:
        span: dict[str, Any] = {
            "trace_id": trace_id,
            "id": ids[item.logical_id],
            "parent_id": ids.get(item.parent) if item.parent else None,
            "name": item.name,
            "kind": item.kind,
            "start_time_unix_nano": item.start_ns,
            "end_time_unix_nano": item.end_ns,
            "start_time_ms": item.start_ns // 1_000_000,
            "end_time_ms": item.end_ns // 1_000_000,
            "resource": {
                "attributes": {
                    "service.namespace": "wdif-case-study",
                    "service.name": item.service,
                }
            },
            "instrumentation_scope": {
                "name": "wdif.case-studies",
                "version": "1.0",
            },
            "attributes": {
                "openinference.span.kind": item.span_type,
                "gen_ai.operation.name": item.operation,
                **item.identity,
                **item.attributes,
            },
        }
        if item.input:
            span["input"] = item.input
        if item.output:
            span["output"] = item.output
        if item.status is not None:
            span["status"] = item.status
        if item.events:
            span["events"] = list(item.events)
        if item.links:
            span["links"] = [
                {"trace_id": trace_id, "span_id": ids[target]}
                for target in item.links
            ]
        spans.append(span)
    return {"spans": spans}


def _replay_artifact(case: CaseStudy, side: str, bundle: EvidenceBundle) -> dict[str, Any]:
    snapshot = EvidenceSnapshotEngine().capture_roots(
        bundle.to_trace_roots(),
        trace_source=f"docs/examples/case-studies/{case.slug}/{side}.json",
    )
    snapshot.snapshot_id = f"{case.slug}:{side}"
    snapshot.created_at_ms = 0
    snapshot.snapshot_hash = snapshot.compute_hash()
    result = ReplayEngine().replay(snapshot)
    diagnostic_diff = {
        key: result.diagnostic_diff[key]
        for key in ("added", "removed", "changed", "changed_count")
    }
    diagnostic_diff["determinism_manifest_valid"] = (
        result.determinism_manifest_valid
    )
    return {
        "schema_version": "wdif.case-study-replay.v1",
        "side": side,
        "snapshot_id": result.snapshot_id,
        "matches_original": result.matches_original,
        "snapshot_hash_valid": result.snapshot_hash_valid,
        "determinism_manifest_valid": result.determinism_manifest_valid,
        "diagnostic_diff": diagnostic_diff,
        "diagnostics": result.replay_diagnostics,
    }


def _ci_outcome(case: CaseStudy, diff_payload: dict[str, Any]) -> dict[str, Any]:
    summary = diff_payload["summary"]
    triggers = [
        {
            "metric": metric,
            "actual": summary.get(metric, 0),
            "threshold": threshold,
        }
        for metric, threshold in sorted(case.ci_policy.items())
        if summary.get(metric, 0) >= threshold
    ]
    return {
        "schema_version": "wdif.case-study-ci.v1",
        "policy": {
            "mode": "block_when_metric_meets_or_exceeds_threshold",
            "thresholds": case.ci_policy,
        },
        "outcome": "failed" if triggers else "passed",
        "exit_code": 1 if triggers else 0,
        "triggers": triggers,
        "summary": summary,
    }


def _write_json(path: Path, value: Any) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _case_readme(
    case: CaseStudy,
    baseline_replay: dict[str, Any],
    candidate_replay: dict[str, Any],
    alignment: dict[str, Any],
    evidence_diff: dict[str, Any],
    ci: dict[str, Any],
) -> str:
    baseline_failures = [
        item["failure_type"] for item in baseline_replay["diagnostics"]
    ]
    candidate_failures = [
        item["failure_type"] for item in candidate_replay["diagnostics"]
    ]
    alignment_summary = json.dumps(alignment["summary"], sort_keys=True)
    diff_summary = json.dumps(evidence_diff["summary"], sort_keys=True)
    return f"""# {case.title}

{case.summary}

## Failure

{case.failure}

## Results

| Artifact | Result |
| --- | --- |
| Baseline replay | `matches_original={str(baseline_replay["matches_original"]).lower()}`; diagnostics: `{baseline_failures}` |
| Candidate replay | `matches_original={str(candidate_replay["matches_original"]).lower()}`; diagnostics: `{candidate_failures}` |
| Alignment | `{alignment_summary}` |
| EvidenceDiff | `{diff_summary}` |
| CI | `{ci["outcome"]}` with exit code `{ci["exit_code"]}` |

## Files

- [baseline.json](baseline.json)
- [candidate.json](candidate.json)
- [baseline-replay.json](baseline-replay.json)
- [candidate-replay.json](candidate-replay.json)
- [alignment.json](alignment.json)
- [evidence-diff.json](evidence-diff.json)
- [ci-outcome.json](ci-outcome.json)

Regenerate this case from the repository root:

```bash
python docs/examples/generate_case_studies.py
```

Verify only this case:

```bash
python docs/examples/run_case_study.py {case.slug}
```
"""


def _index_readme(cases: list[dict[str, Any]]) -> str:
    rows = "\n".join(
        f'| [{item["title"]}]({item["path"]}/README.md) | '
        f'{item["baseline_spans"]} | {item["candidate_spans"]} | '
        f'`{item["ci_outcome"]}` |'
        for item in cases
    )
    return f"""# Runnable WDIF Case Studies

These fixtures demonstrate deterministic replay, ID-independent alignment,
structural EvidenceDiff, and repository-owned CI decisions on realistic AI
system failures.

| Case | Baseline spans | Candidate spans | CI |
| --- | ---: | ---: | --- |
{rows}

Each directory contains:

- `baseline.json` and `candidate.json`;
- normalized baseline and candidate replay results;
- canonical `alignment.json`;
- canonical `evidence-diff.json`;
- `ci-outcome.json`;
- a case-specific README.

Regenerate every artifact:

```bash
python docs/examples/generate_case_studies.py
```

Run and verify one fixture:

```bash
python docs/examples/run_case_study.py rag-retrieval-regression
```

Pass `--enforce-ci` when the command should exit with the case's recorded CI
exit code. All included examples intentionally represent regressions, so their
policy outcomes are `failed`.
"""


def generate(output: Path, seed: int = DEFAULT_SEED) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    manifest_cases = []
    for case in _cases():
        case_dir = output / case.slug
        case_dir.mkdir(parents=True, exist_ok=True)
        baseline_payload = _render_trace(case, "baseline", case.baseline, seed)
        candidate_payload = _render_trace(case, "candidate", case.candidate, seed)
        baseline = EvidenceBundle.from_payload(baseline_payload)
        candidate = EvidenceBundle.from_payload(candidate_payload)
        baseline_replay = _replay_artifact(case, "baseline", baseline)
        candidate_replay = _replay_artifact(case, "candidate", candidate)
        alignment = align_evidence(baseline, candidate).canonical_dict()
        evidence_diff = diff_evidence(
            baseline,
            candidate,
            baseline_diagnostics=baseline_replay["diagnostics"],
            candidate_diagnostics=candidate_replay["diagnostics"],
        ).canonical_dict()
        ci = _ci_outcome(case, evidence_diff)

        _write_json(case_dir / "baseline.json", baseline_payload)
        _write_json(case_dir / "candidate.json", candidate_payload)
        _write_json(case_dir / "baseline-replay.json", baseline_replay)
        _write_json(case_dir / "candidate-replay.json", candidate_replay)
        _write_json(case_dir / "alignment.json", alignment)
        _write_json(case_dir / "evidence-diff.json", evidence_diff)
        _write_json(case_dir / "ci-outcome.json", ci)
        (case_dir / "README.md").write_text(
            _case_readme(
                case,
                baseline_replay,
                candidate_replay,
                alignment,
                evidence_diff,
                ci,
            ),
            encoding="utf-8",
        )
        manifest_cases.append(
            {
                "slug": case.slug,
                "title": case.title,
                "summary": case.summary,
                "path": case.slug,
                "baseline_spans": len(case.baseline),
                "candidate_spans": len(case.candidate),
                "ci_outcome": ci["outcome"],
            }
        )

    manifest = {
        "schema_version": CASE_STUDY_SCHEMA_VERSION,
        "seed": seed,
        "case_count": len(manifest_cases),
        "cases": manifest_cases,
    }
    _write_json(output / "manifest.json", manifest)
    (output / "README.md").write_text(
        _index_readme(manifest_cases),
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate runnable WDIF case studies.")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("docs/examples/case-studies"),
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()
    print(json.dumps(generate(args.output, args.seed), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
