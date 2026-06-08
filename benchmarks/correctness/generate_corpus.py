from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path
from typing import Any

CORPUS_SCHEMA_VERSION = "wdif.benchmark-corpus.v1"
TRUTH_SCHEMA_VERSION = "wdif.benchmark-truth.v1"
DEFAULT_SEED = 20260607


@dataclass(frozen=True)
class OperationSpec:
    logical_id: str
    name: str
    operation: str
    parent: str | None = None
    service: str = "orchestrator"
    kind: str = "INTERNAL"
    identity: dict[str, Any] = field(default_factory=dict)
    attributes: dict[str, Any] = field(default_factory=dict)
    links: tuple[str, ...] = ()
    status: dict[str, Any] | None = None
    start_ns: int | None = None
    end_ns: int | None = None
    events: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class CorpusCase:
    case_id: str
    category: str
    description: str
    baseline: tuple[OperationSpec, ...]
    candidate: tuple[OperationSpec, ...]
    expected_pairs: tuple[tuple[str, str], ...]
    ambiguous_groups: tuple[dict[str, tuple[str, ...]], ...] = ()
    group_matches: tuple[dict[str, tuple[str, ...]], ...] = ()
    baseline_only: tuple[str, ...] = ()
    candidate_only: tuple[str, ...] = ()
    fingerprint_groups: tuple[dict[str, tuple[str, ...]], ...] = ()
    expected_diff: dict[str, int] = field(default_factory=dict)


def _stable_hex(seed: int, case_id: str, side: str, logical_id: str, length: int) -> str:
    material = f"{seed}:{case_id}:{side}:{logical_id}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()[:length]


def _render_trace(
    case: CorpusCase,
    side: str,
    specs: tuple[OperationSpec, ...],
    seed: int,
) -> tuple[dict[str, Any], dict[str, str]]:
    trace_id = _stable_hex(seed, case.case_id, side, "trace", 32)
    ids = {
        spec.logical_id: _stable_hex(seed, case.case_id, side, spec.logical_id, 16)
        for spec in specs
    }
    spans = []
    for spec in specs:
        attributes = {
            "gen_ai.operation.name": spec.operation,
            **spec.identity,
            **spec.attributes,
        }
        span: dict[str, Any] = {
            "trace_id": trace_id,
            "id": ids[spec.logical_id],
            "parent_id": (
                ids.get(spec.parent)
                or _stable_hex(seed, case.case_id, side, f"external:{spec.parent}", 16)
                if spec.parent
                else None
            ),
            "name": spec.name,
            "kind": spec.kind,
            "resource": {
                "attributes": {
                    "service.namespace": "ai",
                    "service.name": spec.service,
                }
            },
            "instrumentation_scope": {
                "name": "wdif.benchmark",
                "version": "1.0",
            },
            "attributes": attributes,
        }
        if spec.start_ns is not None:
            span["start_time_unix_nano"] = spec.start_ns
        if spec.end_ns is not None:
            span["end_time_unix_nano"] = spec.end_ns
        if spec.status is not None:
            span["status"] = spec.status
        if spec.events:
            span["events"] = list(spec.events)
        if spec.links:
            span["links"] = [
                {"trace_id": trace_id, "span_id": ids[target]}
                for target in spec.links
            ]
        spans.append(span)
    return {"spans": spans}, ids


def _truth(
    case: CorpusCase,
    baseline_ids: dict[str, str],
    candidate_ids: dict[str, str],
) -> dict[str, Any]:
    def pair(left: str, right: str) -> dict[str, str]:
        return {
            "baseline_span_id": baseline_ids[left],
            "candidate_span_id": candidate_ids[right],
            "baseline_logical_id": left,
            "candidate_logical_id": right,
        }

    def group(item: dict[str, tuple[str, ...]]) -> dict[str, Any]:
        return {
            "baseline_span_ids": [baseline_ids[value] for value in item["baseline"]],
            "candidate_span_ids": [candidate_ids[value] for value in item["candidate"]],
            "baseline_logical_ids": list(item["baseline"]),
            "candidate_logical_ids": list(item["candidate"]),
        }

    fingerprint_groups = case.fingerprint_groups or tuple(
        {
            "baseline": (left,),
            "candidate": (right,),
        }
        for left, right in case.expected_pairs
    )
    rendered_fingerprint_groups = [group(item) for item in fingerprint_groups]
    membership: dict[tuple[str, str], int] = {}
    for index, item in enumerate(fingerprint_groups):
        membership.update(
            {("baseline", value): index for value in item["baseline"]}
        )
        membership.update(
            {("candidate", value): index for value in item["candidate"]}
        )
    nodes = [
        ("baseline", logical_id, span_id)
        for logical_id, span_id in baseline_ids.items()
    ] + [
        ("candidate", logical_id, span_id)
        for logical_id, span_id in candidate_ids.items()
    ]
    distinct_pairs = []
    for left, right in combinations(nodes, 2):
        left_key = (left[0], left[1])
        right_key = (right[0], right[1])
        if membership.get(left_key) == membership.get(right_key) and left_key in membership:
            continue
        distinct_pairs.append(
            {
                "left_side": left[0],
                "left_span_id": left[2],
                "right_side": right[0],
                "right_span_id": right[2],
            }
        )
    return {
        "schema_version": TRUTH_SCHEMA_VERSION,
        "case_id": case.case_id,
        "category": case.category,
        "description": case.description,
        "expected_pairs": [pair(left, right) for left, right in case.expected_pairs],
        "expected_ambiguous_groups": [group(item) for item in case.ambiguous_groups],
        "expected_group_matches": [group(item) for item in case.group_matches],
        "expected_baseline_only": [baseline_ids[value] for value in case.baseline_only],
        "expected_candidate_only": [candidate_ids[value] for value in case.candidate_only],
        "fingerprint_equivalent_groups": rendered_fingerprint_groups,
        "distinct_fingerprint_pairs": distinct_pairs,
        "expected_diff_summary": case.expected_diff,
    }


def _cases() -> tuple[CorpusCase, ...]:
    linear = (
        OperationSpec("root", "pipeline", "chain", start_ns=0, end_ns=100),
        OperationSpec("prepare", "prepare", "step", parent="root", start_ns=10, end_ns=20),
        OperationSpec("answer", "answer", "chat", parent="root", start_ns=30, end_ns=90),
    )
    return (
        CorpusCase(
            "synthetic-linear",
            "synthetic",
            "Stable three-operation synthetic pipeline.",
            linear,
            linear,
            (("root", "root"), ("prepare", "prepare"), ("answer", "answer")),
            expected_diff={"total_changes": 0},
        ),
        CorpusCase(
            "agent-plan-execute",
            "agent",
            "Planner, tool execution, observation, and final answer with outcome drift.",
            (
                OperationSpec("agent", "agent.run", "invoke_agent", start_ns=0, end_ns=100),
                OperationSpec("plan", "planner.plan", "planning", parent="agent", start_ns=5, end_ns=20),
                OperationSpec(
                    "tool",
                    "weather.call",
                    "execute_tool",
                    parent="agent",
                    identity={"gen_ai.tool.name": "weather"},
                    attributes={"result.size": 1},
                    start_ns=25,
                    end_ns=50,
                ),
                OperationSpec("answer", "model.answer", "chat", parent="agent", start_ns=55, end_ns=95),
            ),
            (
                OperationSpec("agent", "agent.run", "invoke_agent", start_ns=0, end_ns=100),
                OperationSpec("plan", "planner.plan", "planning", parent="agent", start_ns=5, end_ns=20),
                OperationSpec(
                    "tool",
                    "weather.call",
                    "execute_tool",
                    parent="agent",
                    identity={"gen_ai.tool.name": "weather"},
                    attributes={"result.size": 0},
                    status={"code": "ERROR", "message": "provider timeout"},
                    start_ns=25,
                    end_ns=50,
                ),
                OperationSpec("answer", "model.answer", "chat", parent="agent", start_ns=55, end_ns=95),
            ),
            (("agent", "agent"), ("plan", "plan"), ("tool", "tool"), ("answer", "answer")),
            expected_diff={"value_changes": 2, "total_changes": 2},
        ),
        CorpusCase(
            "tool-calling",
            "tool-calling",
            "Two distinct tools with similar topology must not collapse.",
            (
                OperationSpec("root", "assistant", "chat"),
                OperationSpec(
                    "weather",
                    "tool.call",
                    "execute_tool",
                    parent="root",
                    identity={"gen_ai.tool.name": "weather"},
                ),
                OperationSpec(
                    "billing",
                    "tool.call",
                    "execute_tool",
                    parent="root",
                    identity={"gen_ai.tool.name": "billing"},
                ),
                OperationSpec("final", "assistant.final", "chat", parent="root"),
            ),
            (
                OperationSpec("root", "assistant", "chat"),
                OperationSpec(
                    "weather",
                    "tool.call",
                    "execute_tool",
                    parent="root",
                    identity={"gen_ai.tool.name": "weather"},
                    attributes={"cache.hit": True},
                ),
                OperationSpec(
                    "billing",
                    "tool.call",
                    "execute_tool",
                    parent="root",
                    identity={"gen_ai.tool.name": "billing"},
                    attributes={"cache.hit": False},
                ),
                OperationSpec("final", "assistant.final", "chat", parent="root"),
            ),
            (("root", "root"), ("weather", "weather"), ("billing", "billing"), ("final", "final")),
            expected_diff={"value_changes": 2, "total_changes": 2},
        ),
        CorpusCase(
            "rag-pipeline",
            "rag",
            "RAG pipeline with an added citation validation operation.",
            (
                OperationSpec("root", "rag.query", "chain"),
                OperationSpec("embed", "embed.query", "embedding", parent="root"),
                OperationSpec("retrieve", "vector.search", "retrieval", parent="root", service="retrieval"),
                OperationSpec("rerank", "rerank.documents", "reranking", parent="root", service="retrieval"),
                OperationSpec("generate", "generate.answer", "chat", parent="root", service="generation"),
            ),
            (
                OperationSpec("root", "rag.query", "chain"),
                OperationSpec("embed", "embed.query", "embedding", parent="root"),
                OperationSpec("retrieve", "vector.search", "retrieval", parent="root", service="retrieval"),
                OperationSpec("rerank", "rerank.documents", "reranking", parent="root", service="retrieval"),
                OperationSpec("generate", "generate.answer", "chat", parent="root", service="generation"),
                OperationSpec("validate", "validate.citations", "validation", parent="root"),
            ),
            (
                ("root", "root"),
                ("embed", "embed"),
                ("retrieve", "retrieve"),
                ("rerank", "rerank"),
                ("generate", "generate"),
            ),
            candidate_only=("validate",),
            expected_diff={"added_operations": 1, "total_changes": 1},
        ),
        CorpusCase(
            "retry-cardinality",
            "retry",
            "Retry traces combine cardinality drift with equal-cardinality duplicates.",
            (
                OperationSpec("root", "agent", "invoke_agent"),
                OperationSpec(
                    "attempt",
                    "tool.call",
                    "execute_tool",
                    parent="root",
                    identity={"gen_ai.tool.name": "search"},
                ),
                OperationSpec("audit_1", "retry.audit", "step", parent="root"),
                OperationSpec("audit_2", "retry.audit", "step", parent="root"),
            ),
            (
                OperationSpec("root", "agent", "invoke_agent"),
                OperationSpec(
                    "attempt_1",
                    "tool.call",
                    "execute_tool",
                    parent="root",
                    identity={"gen_ai.tool.name": "search"},
                ),
                OperationSpec(
                    "attempt_2",
                    "tool.call",
                    "execute_tool",
                    parent="root",
                    identity={"gen_ai.tool.name": "search"},
                ),
                OperationSpec("audit_a", "retry.audit", "step", parent="root"),
                OperationSpec("audit_b", "retry.audit", "step", parent="root"),
            ),
            (("root", "root"),),
            ambiguous_groups=(
                {
                    "baseline": ("audit_1", "audit_2"),
                    "candidate": ("audit_a", "audit_b"),
                },
            ),
            group_matches=(
                {"baseline": ("attempt",), "candidate": ("attempt_1", "attempt_2")},
            ),
            fingerprint_groups=(
                {"baseline": ("root",), "candidate": ("root",)},
                {"baseline": ("attempt",), "candidate": ("attempt_1", "attempt_2")},
                {
                    "baseline": ("audit_1", "audit_2"),
                    "candidate": ("audit_a", "audit_b"),
                },
            ),
            expected_diff={"ambiguous_groups": 2, "total_changes": 0},
        ),
        CorpusCase(
            "fanout-fanin",
            "fan-out-fan-in",
            "Parallel retrieval branches converge through span links.",
            (
                OperationSpec("root", "workflow", "chain"),
                OperationSpec("web", "search.web", "execute_tool", parent="root", identity={"gen_ai.tool.name": "web"}),
                OperationSpec("db", "search.db", "execute_tool", parent="root", identity={"gen_ai.tool.name": "database"}),
                OperationSpec("join", "synthesize", "chat", parent="root", links=("web", "db")),
            ),
            (
                OperationSpec("root", "workflow", "chain"),
                OperationSpec("web", "search.web", "execute_tool", parent="root", identity={"gen_ai.tool.name": "web"}),
                OperationSpec("db", "search.db", "execute_tool", parent="root", identity={"gen_ai.tool.name": "database"}),
                OperationSpec("join", "synthesize", "chat", parent="root", links=("web", "db")),
            ),
            (("root", "root"), ("web", "web"), ("db", "db"), ("join", "join")),
            expected_diff={"total_changes": 0},
        ),
        CorpusCase(
            "partial-timestamps",
            "partial-trace",
            "A partial candidate export drops a downstream operation and retains incomplete timing.",
            (
                OperationSpec("root", "workflow", "chain"),
                OperationSpec("retrieve", "retrieve", "retrieval", parent="root"),
                OperationSpec("answer", "answer", "chat", parent="root"),
            ),
            (
                OperationSpec("root", "workflow", "chain", start_ns=0, end_ns=30),
                OperationSpec("retrieve", "retrieve", "retrieval", parent="root", start_ns=5, end_ns=20),
            ),
            (("root", "root"), ("retrieve", "retrieve")),
            baseline_only=("answer",),
            expected_diff={
                "removed_operations": 1,
                "ordering_changes": 1,
                "total_changes": 2,
            },
        ),
        CorpusCase(
            "missing-parent",
            "missing-parent",
            "Equivalent orphan operations reference absent parents with different IDs.",
            (
                OperationSpec("orphan", "search", "execute_tool", parent="absent", identity={"gen_ai.tool.name": "search"}),
            ),
            (
                OperationSpec("orphan", "search", "execute_tool", parent="absent", identity={"gen_ai.tool.name": "search"}),
            ),
            (("orphan", "orphan"),),
            expected_diff={"total_changes": 0},
        ),
        CorpusCase(
            "randomized-identifiers",
            "span-id-randomization",
            "Equivalent operations use unrelated trace and span identifiers.",
            (
                OperationSpec("root", "agent", "invoke_agent"),
                OperationSpec("tool", "lookup", "execute_tool", parent="root", identity={"gen_ai.tool.name": "catalog"}),
                OperationSpec("answer", "answer", "chat", parent="root"),
            ),
            (
                OperationSpec("root", "agent", "invoke_agent"),
                OperationSpec("tool", "lookup", "execute_tool", parent="root", identity={"gen_ai.tool.name": "catalog"}),
                OperationSpec("answer", "answer", "chat", parent="root"),
            ),
            (("root", "root"), ("tool", "tool"), ("answer", "answer")),
            expected_diff={"total_changes": 0},
        ),
        CorpusCase(
            "topology-mutation",
            "topology-mutation",
            "The answer operation moves below retrieval without changing identity.",
            (
                OperationSpec("root", "rag", "chain"),
                OperationSpec("retrieve", "search", "retrieval", parent="root", service="retrieval"),
                OperationSpec("answer", "answer", "chat", parent="root", service="generation"),
            ),
            (
                OperationSpec("root", "rag", "chain"),
                OperationSpec("retrieve", "search", "retrieval", parent="root", service="retrieval"),
                OperationSpec("answer", "answer", "chat", parent="retrieve", service="generation"),
            ),
            (("root", "root"), ("retrieve", "retrieve"), ("answer", "answer")),
            expected_diff={"topology_changes": 2, "total_changes": 2},
        ),
    )


def generate(output: Path, seed: int = DEFAULT_SEED) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    entries = []
    for case in _cases():
        case_dir = output / case.case_id
        case_dir.mkdir(parents=True, exist_ok=True)
        baseline, baseline_ids = _render_trace(case, "baseline", case.baseline, seed)
        candidate, candidate_ids = _render_trace(case, "candidate", case.candidate, seed)
        truth = _truth(case, baseline_ids, candidate_ids)
        _write_json(case_dir / "baseline.json", baseline)
        _write_json(case_dir / "candidate.json", candidate)
        _write_json(case_dir / "truth.json", truth)
        entries.append(
            {
                "case_id": case.case_id,
                "category": case.category,
                "path": case.case_id,
                "baseline_spans": len(case.baseline),
                "candidate_spans": len(case.candidate),
            }
        )
    manifest = {
        "schema_version": CORPUS_SCHEMA_VERSION,
        "seed": seed,
        "case_count": len(entries),
        "cases": entries,
    }
    _write_json(output / "manifest.json", manifest)
    return manifest


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the WDIF correctness corpus.")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("benchmarks/corpus/v1"),
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()
    manifest = generate(args.output, seed=args.seed)
    print(json.dumps(manifest, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
