from __future__ import annotations

import copy
import random

from hypothesis import given, strategies as st

from wdif.alignment import align_evidence, generate_candidates
from wdif.evidence import EvidenceBundle


def span(
    span_id: str,
    name: str,
    operation: str,
    *,
    trace_id: str = "trace-a",
    parent_id: str | None = None,
    service: str = "planner",
    kind: str = "INTERNAL",
    attributes: dict | None = None,
    links: list[dict] | None = None,
    status: dict | None = None,
    output: dict | None = None,
    start_ns: int | None = None,
) -> dict:
    semantic_attributes = {
        "gen_ai.operation.name": operation,
        **(attributes or {}),
    }
    result = {
        "trace_id": trace_id,
        "id": span_id,
        "parent_id": parent_id,
        "name": name,
        "kind": kind,
        "resource": {
            "attributes": {
                "service.namespace": "ai",
                "service.name": service,
            }
        },
        "attributes": semantic_attributes,
    }
    if links is not None:
        result["links"] = links
    if status is not None:
        result["status"] = status
    if output is not None:
        result["output"] = output
    if start_ns is not None:
        result["start_time_unix_nano"] = start_ns
        result["end_time_unix_nano"] = start_ns + 10
    return result


def bundle(spans: list[dict]) -> EvidenceBundle:
    return EvidenceBundle.from_payload({"spans": spans})


def classifications(result) -> list[str]:
    return [record.classification for record in result.records]


@given(
    baseline_trace=st.uuids().map(lambda value: value.hex),
    candidate_trace=st.uuids().map(lambda value: value.hex),
    baseline_root=st.uuids().map(lambda value: value.hex[:16]),
    baseline_child=st.uuids().map(lambda value: value.hex[:16]),
    candidate_root=st.uuids().map(lambda value: value.hex[:16]),
    candidate_child=st.uuids().map(lambda value: value.hex[:16]),
)
def test_alignment_is_invariant_to_randomized_trace_and_span_ids(
    baseline_trace: str,
    candidate_trace: str,
    baseline_root: str,
    baseline_child: str,
    candidate_root: str,
    candidate_child: str,
):
    baseline = bundle(
        [
            span(baseline_root, "agent", "invoke_agent", trace_id=baseline_trace),
            span(
                baseline_child,
                "search",
                "execute_tool",
                trace_id=baseline_trace,
                parent_id=baseline_root,
                attributes={"gen_ai.tool.name": "Search"},
            ),
        ]
    )
    candidate = bundle(
        [
            span(candidate_root, "agent", "invoke_agent", trace_id=candidate_trace),
            span(
                candidate_child,
                "search",
                "execute_tool",
                trace_id=candidate_trace,
                parent_id=candidate_root,
                attributes={"gen_ai.tool.name": "Search"},
            ),
        ]
    )

    result = align_evidence(baseline, candidate)

    assert classifications(result) == ["matched", "matched"]
    assert all(record.confidence == 1.0 for record in result.records)


def test_alignment_output_is_byte_stable_across_randomized_input_order():
    baseline_spans = [
        span("root-a", "agent", "invoke_agent"),
        span("search-a", "search", "execute_tool", parent_id="root-a", attributes={"gen_ai.tool.name": "Search"}),
        span("chat-a", "answer", "chat", parent_id="root-a"),
    ]
    candidate_spans = [
        span("root-b", "agent", "invoke_agent", trace_id="trace-b"),
        span("search-b", "search", "execute_tool", trace_id="trace-b", parent_id="root-b", attributes={"gen_ai.tool.name": "Search"}),
        span("chat-b", "answer", "chat", trace_id="trace-b", parent_id="root-b"),
    ]
    expected = align_evidence(bundle(baseline_spans), bundle(candidate_spans)).canonical_bytes()

    for seed in range(20):
        shuffled_baseline = copy.deepcopy(baseline_spans)
        shuffled_candidate = copy.deepcopy(candidate_spans)
        random.Random(seed).shuffle(shuffled_baseline)
        random.Random(seed + 100).shuffle(shuffled_candidate)
        actual = align_evidence(
            bundle(shuffled_baseline),
            bundle(shuffled_candidate),
        ).canonical_bytes()
        assert actual == expected


def test_indistinguishable_duplicate_siblings_are_ambiguous_not_guessed():
    baseline = bundle(
        [
            span("root-a", "agent", "invoke_agent"),
            span("tool-a1", "search", "execute_tool", parent_id="root-a", attributes={"gen_ai.tool.name": "Search"}),
            span("tool-a2", "search", "execute_tool", parent_id="root-a", attributes={"gen_ai.tool.name": "Search"}),
        ]
    )
    candidate = bundle(
        [
            span("root-b", "agent", "invoke_agent", trace_id="trace-b"),
            span("tool-b1", "search", "execute_tool", trace_id="trace-b", parent_id="root-b", attributes={"gen_ai.tool.name": "Search"}),
            span("tool-b2", "search", "execute_tool", trace_id="trace-b", parent_id="root-b", attributes={"gen_ai.tool.name": "Search"}),
        ]
    )

    result = align_evidence(baseline, candidate)
    ambiguous = [record for record in result.records if record.classification == "ambiguous"]

    assert classifications(result).count("matched") == 1
    assert len(ambiguous) == 1
    assert len(ambiguous[0].baseline) == 2
    assert len(ambiguous[0].candidate) == 2
    assert "Indistinguishable duplicate operations" in ambiguous[0].ambiguity_reason


def test_cardinality_change_is_group_matched_without_pair_guessing():
    baseline = bundle(
        [
            span("root-a", "agent", "invoke_agent"),
            span("tool-a", "search", "execute_tool", parent_id="root-a", attributes={"gen_ai.tool.name": "Search"}),
        ]
    )
    candidate = bundle(
        [
            span("root-b", "agent", "invoke_agent", trace_id="trace-b"),
            span("tool-b1", "search", "execute_tool", trace_id="trace-b", parent_id="root-b", attributes={"gen_ai.tool.name": "Search"}),
            span("tool-b2", "search", "execute_tool", trace_id="trace-b", parent_id="root-b", attributes={"gen_ai.tool.name": "Search"}),
        ]
    )

    result = align_evidence(baseline, candidate)
    group = [record for record in result.records if record.classification == "group_matched"]

    assert len(group) == 1
    assert len(group[0].baseline) == 1
    assert len(group[0].candidate) == 2


def test_fan_out_and_link_fan_in_are_structurally_stable():
    baseline = bundle(
        [
            span("root-a", "agent", "invoke_agent"),
            span("search-a", "search", "execute_tool", parent_id="root-a", attributes={"gen_ai.tool.name": "Search"}),
            span("db-a", "database", "execute_tool", parent_id="root-a", attributes={"gen_ai.tool.name": "Database"}),
            span(
                "join-a",
                "synthesize",
                "chat",
                parent_id="root-a",
                links=[
                    {"trace_id": "trace-a", "span_id": "search-a"},
                    {"trace_id": "trace-a", "span_id": "db-a"},
                ],
            ),
        ]
    )
    candidate = bundle(
        [
            span("join-b", "synthesize", "chat", trace_id="trace-b", parent_id="root-b", links=[
                {"trace_id": "trace-b", "span_id": "search-b"},
                {"trace_id": "trace-b", "span_id": "db-b"},
            ]),
            span("db-b", "database", "execute_tool", trace_id="trace-b", parent_id="root-b", attributes={"gen_ai.tool.name": "Database"}),
            span("root-b", "agent", "invoke_agent", trace_id="trace-b"),
            span("search-b", "search", "execute_tool", trace_id="trace-b", parent_id="root-b", attributes={"gen_ai.tool.name": "Search"}),
        ]
    )

    result = align_evidence(baseline, candidate)

    assert classifications(result) == ["matched"] * 4


def test_missing_parents_are_preserved_as_structural_uncertainty():
    baseline = bundle(
        [span("child-a", "search", "execute_tool", parent_id="missing-a", attributes={"gen_ai.tool.name": "Search"})]
    )
    candidate = bundle(
        [span("child-b", "search", "execute_tool", trace_id="trace-b", parent_id="missing-b", attributes={"gen_ai.tool.name": "Search"})]
    )

    result = align_evidence(baseline, candidate)

    assert classifications(result) == ["matched"]
    assert "Equivalent parent/child/link neighborhood." in result.records[0].evidence


def test_cross_trace_span_id_collisions_do_not_corrupt_topology():
    baseline = bundle(
        [
            span("same", "agent", "invoke_agent", trace_id="trace-1"),
            span("child", "search", "execute_tool", trace_id="trace-1", parent_id="same", attributes={"gen_ai.tool.name": "Search"}),
            span("same", "agent", "invoke_agent", trace_id="trace-2", service="worker"),
            span("child", "database", "execute_tool", trace_id="trace-2", parent_id="same", service="worker", attributes={"gen_ai.tool.name": "Database"}),
        ]
    )
    candidate = bundle(
        [
            span("root-x", "agent", "invoke_agent", trace_id="trace-x"),
            span("child-x", "search", "execute_tool", trace_id="trace-x", parent_id="root-x", attributes={"gen_ai.tool.name": "Search"}),
            span("root-y", "agent", "invoke_agent", trace_id="trace-y", service="worker"),
            span("child-y", "database", "execute_tool", trace_id="trace-y", parent_id="root-y", service="worker", attributes={"gen_ai.tool.name": "Database"}),
        ]
    )

    result = align_evidence(baseline, candidate)

    assert classifications(result) == ["matched"] * 4


def test_outcome_fields_do_not_participate_in_identity_matching():
    baseline = bundle(
        [
            span(
                "one",
                "chat",
                "chat",
                status={"code": "OK"},
                output={"text": "baseline output", "token_count": 10},
                start_ns=100,
            )
        ]
    )
    candidate = bundle(
        [
            span(
                "two",
                "chat",
                "chat",
                trace_id="trace-b",
                status={"code": "ERROR", "message": "failed"},
                output={"text": "different output", "token_count": 999},
                start_ns=9_999_999,
            )
        ]
    )

    result = align_evidence(baseline, candidate)
    pairs = generate_candidates(baseline, candidate)

    assert classifications(result) == ["matched"]
    assert len(pairs) == 1
    assert pairs[0].score == 1.0


def test_semantic_evidence_can_match_when_span_name_changes():
    baseline = bundle(
        [
            span("root-a", "planner.run", "invoke_agent"),
            span(
                "tool-a",
                "search_documents",
                "execute_tool",
                parent_id="root-a",
                attributes={"gen_ai.tool.name": "Search"},
            ),
        ]
    )
    candidate = bundle(
        [
            span("root-b", "planner.run", "invoke_agent", trace_id="trace-b"),
            span(
                "tool-b",
                "search_documents_v2",
                "execute_tool",
                trace_id="trace-b",
                parent_id="root-b",
                attributes={"gen_ai.tool.name": "Search"},
            ),
        ]
    )

    result = align_evidence(baseline, candidate)
    tool_match = next(
        record
        for record in result.records
        if record.baseline and record.baseline[0].operation_type == "execute_tool"
    )

    assert tool_match.classification == "matched"
    assert tool_match.confidence >= 0.68
    assert tool_match.confidence < 1.0


def test_unmatched_operations_are_classified_on_the_correct_side():
    baseline = bundle(
        [
            span("shared-a", "agent", "invoke_agent"),
            span("removed-a", "search", "execute_tool", attributes={"gen_ai.tool.name": "Search"}),
        ]
    )
    candidate = bundle(
        [
            span("shared-b", "agent", "invoke_agent", trace_id="trace-b"),
            span("added-b", "database", "execute_tool", trace_id="trace-b", attributes={"gen_ai.tool.name": "Database"}),
        ]
    )

    result = align_evidence(baseline, candidate)

    assert classifications(result) == [
        "matched",
        "baseline_only",
        "candidate_only",
    ]
