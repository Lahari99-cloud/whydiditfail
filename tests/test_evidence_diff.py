from __future__ import annotations

import copy
import random

from hypothesis import given, strategies as st

from wdif.evidence import EvidenceBundle
from wdif.evidence_diff import diff_evidence


def span(
    span_id: str,
    name: str,
    operation: str,
    *,
    trace_id: str = "trace-a",
    parent_id: str | None = None,
    service: str = "planner",
    instance: str = "pod-1",
    scope_name: str = "openinference",
    scope_version: str = "1.0",
    attributes: dict | None = None,
    links: list[dict] | None = None,
    events: list[dict] | None = None,
    status: dict | None = None,
    start_ns: int | None = None,
    end_ns: int | None = None,
) -> dict:
    result = {
        "trace_id": trace_id,
        "id": span_id,
        "parent_id": parent_id,
        "name": name,
        "kind": "INTERNAL",
        "resource": {
            "attributes": {
                "service.namespace": "ai",
                "service.name": service,
                "service.instance.id": instance,
            }
        },
        "instrumentation_scope": {
            "name": scope_name,
            "version": scope_version,
        },
        "attributes": {
            "gen_ai.operation.name": operation,
            **(attributes or {}),
        },
    }
    if links is not None:
        result["links"] = links
    if events is not None:
        result["events"] = events
    if status is not None:
        result["status"] = status
    if start_ns is not None:
        result["start_time_unix_nano"] = start_ns
    if end_ns is not None:
        result["end_time_unix_nano"] = end_ns
    return result


def bundle(spans: list[dict]) -> EvidenceBundle:
    return EvidenceBundle.from_payload({"spans": spans})


def summary(diff):
    return diff.canonical_dict()["summary"]


@given(
    trace_a=st.uuids().map(lambda value: value.hex),
    trace_b=st.uuids().map(lambda value: value.hex),
    root_a=st.uuids().map(lambda value: value.hex[:16]),
    root_b=st.uuids().map(lambda value: value.hex[:16]),
    child_a=st.uuids().map(lambda value: value.hex[:16]),
    child_b=st.uuids().map(lambda value: value.hex[:16]),
)
def test_diff_is_stable_across_randomized_ids(
    trace_a: str,
    trace_b: str,
    root_a: str,
    root_b: str,
    child_a: str,
    child_b: str,
):
    before = bundle(
        [
            span(root_a, "agent", "invoke_agent", trace_id=trace_a),
            span(child_a, "search", "execute_tool", trace_id=trace_a, parent_id=root_a, attributes={"gen_ai.tool.name": "Search"}),
        ]
    )
    after = bundle(
        [
            span(root_b, "agent", "invoke_agent", trace_id=trace_b),
            span(child_b, "search", "execute_tool", trace_id=trace_b, parent_id=root_b, attributes={"gen_ai.tool.name": "Search"}),
        ]
    )

    diff = diff_evidence(before, after)

    assert summary(diff)["total_changes"] == 0
    assert diff.canonical_dict()["alignment"]["summary"] == {"matched": 2}


def test_diff_output_is_byte_stable_across_reordered_spans():
    before_spans = [
        span("root-a", "agent", "invoke_agent", start_ns=0, end_ns=10),
        span("search-a", "search", "execute_tool", parent_id="root-a", attributes={"gen_ai.tool.name": "Search"}, start_ns=11, end_ns=20),
        span("chat-a", "answer", "chat", parent_id="root-a", start_ns=21, end_ns=30),
    ]
    after_spans = [
        span("root-b", "agent", "invoke_agent", trace_id="trace-b", start_ns=0, end_ns=10),
        span("search-b", "search", "execute_tool", trace_id="trace-b", parent_id="root-b", attributes={"gen_ai.tool.name": "Search"}, start_ns=11, end_ns=20),
        span("chat-b", "answer", "chat", trace_id="trace-b", parent_id="root-b", start_ns=21, end_ns=30),
    ]
    expected = diff_evidence(bundle(before_spans), bundle(after_spans)).canonical_bytes()

    for seed in range(20):
        left = copy.deepcopy(before_spans)
        right = copy.deepcopy(after_spans)
        random.Random(seed).shuffle(left)
        random.Random(seed + 50).shuffle(right)
        assert diff_evidence(bundle(left), bundle(right)).canonical_bytes() == expected


def test_added_and_removed_operations_are_reported():
    before = bundle(
        [
            span("shared-a", "agent", "invoke_agent"),
            span("removed-a", "search", "execute_tool", attributes={"gen_ai.tool.name": "Search"}),
        ]
    )
    after = bundle(
        [
            span("shared-b", "agent", "invoke_agent", trace_id="trace-b"),
            span("added-b", "database", "execute_tool", trace_id="trace-b", attributes={"gen_ai.tool.name": "Database"}),
        ]
    )

    diff = diff_evidence(before, after).canonical_dict()

    assert len(diff["operations"]["removed"]) == 1
    assert len(diff["operations"]["added"]) == 1
    assert diff["summary"]["added_operations"] == 1
    assert diff["summary"]["removed_operations"] == 1


def test_parent_child_topology_mutation_is_detected():
    before = bundle(
        [
            span("root-a", "agent", "invoke_agent"),
            span("search-a", "search", "execute_tool", parent_id="root-a", attributes={"gen_ai.tool.name": "Search"}),
            span("chat-a", "answer", "chat", parent_id="root-a"),
        ]
    )
    after = bundle(
        [
            span("root-b", "agent", "invoke_agent", trace_id="trace-b"),
            span("search-b", "search", "execute_tool", trace_id="trace-b", parent_id="root-b", attributes={"gen_ai.tool.name": "Search"}),
            span("chat-b", "answer", "chat", trace_id="trace-b", parent_id="search-b"),
        ]
    )

    changes = diff_evidence(before, after).canonical_dict()["topology_changes"]

    assert {change["change"] for change in changes} == {"added", "removed"}
    assert all(change["relation"] == "parent_child" for change in changes)


def test_link_topology_mutation_in_fan_in_is_detected():
    before = bundle(
        [
            span("root-a", "agent", "invoke_agent"),
            span("search-a", "search", "execute_tool", parent_id="root-a", attributes={"gen_ai.tool.name": "Search"}),
            span("db-a", "database", "execute_tool", parent_id="root-a", attributes={"gen_ai.tool.name": "Database"}),
            span("join-a", "join", "chat", parent_id="root-a", links=[
                {"trace_id": "trace-a", "span_id": "search-a"},
                {"trace_id": "trace-a", "span_id": "db-a"},
            ]),
        ]
    )
    after = bundle(
        [
            span("root-b", "agent", "invoke_agent", trace_id="trace-b"),
            span("search-b", "search", "execute_tool", trace_id="trace-b", parent_id="root-b", attributes={"gen_ai.tool.name": "Search"}),
            span("db-b", "database", "execute_tool", trace_id="trace-b", parent_id="root-b", attributes={"gen_ai.tool.name": "Database"}),
            span("join-b", "join", "chat", trace_id="trace-b", parent_id="root-b", links=[
                {"trace_id": "trace-b", "span_id": "search-b"},
            ]),
        ]
    )

    changes = diff_evidence(before, after).canonical_dict()["topology_changes"]

    assert any(change["relation"] == "link" and change["change"] == "removed" for change in changes)


def test_ordering_diffs_use_only_comparable_nanosecond_intervals():
    before = bundle(
        [
            span("first-a", "first", "step", start_ns=0, end_ns=10),
            span("second-a", "second", "step", attributes={"gen_ai.tool.name": "Second"}, start_ns=20, end_ns=30),
        ]
    )
    after = bundle(
        [
            span("first-b", "first", "step", trace_id="trace-b", start_ns=20, end_ns=30),
            span("second-b", "second", "step", trace_id="trace-b", attributes={"gen_ai.tool.name": "Second"}, start_ns=0, end_ns=10),
        ]
    )

    ordering = diff_evidence(before, after).canonical_dict()["ordering_changes"]

    assert len(ordering) == 1
    assert ordering[0]["before"] == "before"
    assert ordering[0]["after"] == "after"


def test_ordering_is_unknown_for_partial_traces_and_reported_explicitly():
    before = bundle(
        [
            span("first-a", "first", "step"),
            span("second-a", "second", "step", attributes={"gen_ai.tool.name": "Second"}),
        ]
    )
    after = bundle(
        [
            span("first-b", "first", "step", trace_id="trace-b", start_ns=0, end_ns=10),
            span("second-b", "second", "step", trace_id="trace-b", attributes={"gen_ai.tool.name": "Second"}, start_ns=20, end_ns=30),
        ]
    )

    ordering = diff_evidence(before, after).canonical_dict()["ordering_changes"]

    assert len(ordering) == 1
    assert ordering[0]["before"] == "unknown"
    assert ordering[0]["after"] == "before"
    assert "absent" in ordering[0]["uncertainty"]


def test_service_scope_attribute_event_and_status_changes_are_detected():
    before = bundle(
        [
            span(
                "chat-a",
                "chat",
                "chat",
                attributes={"model": "a"},
                events=[{"name": "event", "attributes": {"phase": "start"}}],
                status={"code": "OK"},
                scope_version="1.0",
            )
        ]
    )
    after = bundle(
        [
            span(
                "chat-b",
                "chat",
                "chat",
                trace_id="trace-b",
                instance="pod-2",
                attributes={"model": "b"},
                events=[{"name": "event", "attributes": {"phase": "end"}}],
                status={"code": "ERROR", "message": "failed"},
                scope_version="1.1",
            )
        ]
    )

    categories = {
        change["category"]
        for change in diff_evidence(before, after).canonical_dict()["value_changes"]
    }

    assert {"service", "instrumentation_scope", "attributes", "events", "status"} <= categories


def test_diagnostics_are_remapped_through_aligned_operations():
    before = bundle([span("chat-a", "chat", "chat")])
    after = bundle([span("chat-b", "chat", "chat", trace_id="trace-b")])
    before_diagnostics = [
        {
            "trace_id": "trace-a",
            "target_span_id": "chat-a",
            "failure_type": "UNGROUNDED_ANSWER",
            "severity": "WARNING",
        }
    ]
    after_diagnostics = [
        {
            "trace_id": "trace-b",
            "target_span_id": "chat-b",
            "failure_type": "UNGROUNDED_ANSWER",
            "severity": "CRITICAL",
        }
    ]

    diagnostics = diff_evidence(
        before,
        after,
        baseline_diagnostics=before_diagnostics,
        candidate_diagnostics=after_diagnostics,
    ).canonical_dict()["diagnostics"]

    assert len(diagnostics["changed"]) == 1
    assert diagnostics["added"] == []
    assert diagnostics["removed"] == []


def test_duplicate_operation_diagnostics_remain_unresolved_and_ambiguous():
    before = bundle(
        [
            span("root-a", "agent", "invoke_agent"),
            span("tool-a1", "search", "execute_tool", parent_id="root-a", attributes={"gen_ai.tool.name": "Search"}),
            span("tool-a2", "search", "execute_tool", parent_id="root-a", attributes={"gen_ai.tool.name": "Search"}),
        ]
    )
    after = bundle(
        [
            span("root-b", "agent", "invoke_agent", trace_id="trace-b"),
            span("tool-b1", "search", "execute_tool", trace_id="trace-b", parent_id="root-b", attributes={"gen_ai.tool.name": "Search"}),
            span("tool-b2", "search", "execute_tool", trace_id="trace-b", parent_id="root-b", attributes={"gen_ai.tool.name": "Search"}),
        ]
    )

    diff = diff_evidence(
        before,
        after,
        baseline_diagnostics=[
            {
                "trace_id": "trace-a",
                "target_span_id": "tool-a1",
                "failure_type": "TOOL_ERROR",
            }
        ],
    ).canonical_dict()

    assert diff["operations"]["ambiguous"]
    assert diff["diagnostics"]["unresolved"][0]["reason"] == "ambiguous_operation"


def test_retry_cardinality_change_is_group_matched():
    before = bundle(
        [
            span("root-a", "agent", "invoke_agent"),
            span("tool-a", "search", "execute_tool", parent_id="root-a", attributes={"gen_ai.tool.name": "Search"}),
        ]
    )
    after = bundle(
        [
            span("root-b", "agent", "invoke_agent", trace_id="trace-b"),
            span("tool-b1", "search", "execute_tool", trace_id="trace-b", parent_id="root-b", attributes={"gen_ai.tool.name": "Search"}),
            span("tool-b2", "search", "execute_tool", trace_id="trace-b", parent_id="root-b", attributes={"gen_ai.tool.name": "Search"}),
        ]
    )

    diff = diff_evidence(before, after).canonical_dict()

    assert diff["alignment"]["summary"]["group_matched"] == 1
    assert diff["operations"]["ambiguous"][0]["classification"] == "group_matched"


def test_cross_trace_span_id_collisions_do_not_create_false_topology_changes():
    before = bundle(
        [
            span("same", "agent", "invoke_agent", trace_id="trace-1"),
            span("child", "search", "execute_tool", trace_id="trace-1", parent_id="same", attributes={"gen_ai.tool.name": "Search"}),
            span("same", "agent", "invoke_agent", trace_id="trace-2", service="worker"),
            span("child", "database", "execute_tool", trace_id="trace-2", parent_id="same", service="worker", attributes={"gen_ai.tool.name": "Database"}),
        ]
    )
    after = bundle(
        [
            span("root-x", "agent", "invoke_agent", trace_id="trace-x"),
            span("child-x", "search", "execute_tool", trace_id="trace-x", parent_id="root-x", attributes={"gen_ai.tool.name": "Search"}),
            span("root-y", "agent", "invoke_agent", trace_id="trace-y", service="worker"),
            span("child-y", "database", "execute_tool", trace_id="trace-y", parent_id="root-y", service="worker", attributes={"gen_ai.tool.name": "Database"}),
        ]
    )

    diff = diff_evidence(before, after).canonical_dict()

    assert diff["alignment"]["summary"] == {"matched": 4}
    assert diff["topology_changes"] == []
