from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import combinations
from typing import Any

from wdif.alignment import AlignmentRecord, AlignmentResult, OperationReference, align_evidence
from wdif.evidence import (
    EvidenceBundle,
    InstrumentationScopeEvidence,
    ResourceEvidence,
    SpanEvidence,
    canonical_json,
)

EVIDENCE_DIFF_SCHEMA_VERSION = "wdif.evidence-diff.v1"
EVIDENCE_DIFF_ALGORITHM_VERSION = "wdif.structural-regression.v1"
ORDERING_ALGORITHM_VERSION = "wdif.interval-ordering.v1"


@dataclass(frozen=True)
class ValueChange:
    operation_key: str
    category: str
    before: Any
    after: Any

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation_key": self.operation_key,
            "category": self.category,
            "before": self.before,
            "after": self.after,
        }


@dataclass(frozen=True)
class TopologyChange:
    relation: str
    change: str
    source_operation_key: str
    target_operation_key: str
    before: Any = None
    after: Any = None

    def to_dict(self) -> dict[str, Any]:
        data = {
            "relation": self.relation,
            "change": self.change,
            "source_operation_key": self.source_operation_key,
            "target_operation_key": self.target_operation_key,
        }
        if self.before is not None:
            data["before"] = self.before
        if self.after is not None:
            data["after"] = self.after
        return data


@dataclass(frozen=True)
class OrderingChange:
    first_operation_key: str
    second_operation_key: str
    before: str
    after: str
    baseline_clock_domain: str | None
    candidate_clock_domain: str | None
    uncertainty: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data = {
            "first_operation_key": self.first_operation_key,
            "second_operation_key": self.second_operation_key,
            "before": self.before,
            "after": self.after,
            "baseline_clock_domain": self.baseline_clock_domain,
            "candidate_clock_domain": self.candidate_clock_domain,
        }
        if self.uncertainty:
            data["uncertainty"] = self.uncertainty
        return data


@dataclass(frozen=True)
class DiagnosticDiff:
    added: list[dict[str, Any]] = field(default_factory=list)
    removed: list[dict[str, Any]] = field(default_factory=list)
    changed: list[dict[str, Any]] = field(default_factory=list)
    unresolved: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "added": sorted(self.added, key=canonical_json),
            "removed": sorted(self.removed, key=canonical_json),
            "changed": sorted(self.changed, key=canonical_json),
            "unresolved": sorted(self.unresolved, key=canonical_json),
        }


@dataclass(frozen=True)
class EvidenceDiff:
    alignment: AlignmentResult
    added_operations: list[dict[str, Any]]
    removed_operations: list[dict[str, Any]]
    ambiguous_operations: list[dict[str, Any]]
    topology_changes: list[TopologyChange]
    ordering_changes: list[OrderingChange]
    value_changes: list[ValueChange]
    diagnostic_diff: DiagnosticDiff
    schema_version: str = EVIDENCE_DIFF_SCHEMA_VERSION
    algorithm_version: str = EVIDENCE_DIFF_ALGORITHM_VERSION
    ordering_algorithm_version: str = ORDERING_ALGORITHM_VERSION

    def canonical_dict(self) -> dict[str, Any]:
        summary = {
            "added_operations": len(self.added_operations),
            "removed_operations": len(self.removed_operations),
            "ambiguous_groups": len(self.ambiguous_operations),
            "topology_changes": len(self.topology_changes),
            "ordering_changes": len(self.ordering_changes),
            "value_changes": len(self.value_changes),
            "diagnostics_added": len(self.diagnostic_diff.added),
            "diagnostics_removed": len(self.diagnostic_diff.removed),
            "diagnostics_changed": len(self.diagnostic_diff.changed),
            "diagnostics_unresolved": len(self.diagnostic_diff.unresolved),
        }
        summary["total_changes"] = sum(
            value for key, value in summary.items() if key != "ambiguous_groups"
        )
        return {
            "schema_version": self.schema_version,
            "algorithm_version": self.algorithm_version,
            "ordering_algorithm_version": self.ordering_algorithm_version,
            "alignment": self.alignment.canonical_dict(),
            "operations": {
                "added": sorted(self.added_operations, key=canonical_json),
                "removed": sorted(self.removed_operations, key=canonical_json),
                "ambiguous": sorted(self.ambiguous_operations, key=canonical_json),
            },
            "topology_changes": [
                item.to_dict()
                for item in sorted(
                    self.topology_changes,
                    key=lambda item: (
                        item.relation,
                        item.change,
                        item.source_operation_key,
                        item.target_operation_key,
                        canonical_json(item.before),
                        canonical_json(item.after),
                    ),
                )
            ],
            "ordering_changes": [
                item.to_dict()
                for item in sorted(
                    self.ordering_changes,
                    key=lambda item: (
                        item.first_operation_key,
                        item.second_operation_key,
                        item.before,
                        item.after,
                    ),
                )
            ],
            "value_changes": [
                item.to_dict()
                for item in sorted(
                    self.value_changes,
                    key=lambda item: (
                        item.operation_key,
                        item.category,
                        canonical_json(item.before),
                        canonical_json(item.after),
                    ),
                )
            ],
            "diagnostics": self.diagnostic_diff.to_dict(),
            "summary": summary,
        }

    def canonical_json(self) -> str:
        return canonical_json(self.canonical_dict())

    def canonical_bytes(self) -> bytes:
        return self.canonical_json().encode("utf-8")


@dataclass(frozen=True)
class _MatchedOperation:
    operation_key: str
    baseline_reference: OperationReference
    candidate_reference: OperationReference
    baseline_span: SpanEvidence
    candidate_span: SpanEvidence


def diff_evidence(
    baseline: EvidenceBundle,
    candidate: EvidenceBundle,
    baseline_diagnostics: list[dict[str, Any]] | None = None,
    candidate_diagnostics: list[dict[str, Any]] | None = None,
) -> EvidenceDiff:
    alignment = align_evidence(baseline, candidate)
    baseline_index = _BundleIndex(baseline)
    candidate_index = _BundleIndex(candidate)
    matched = _matched_operations(alignment, baseline_index, candidate_index)

    added = [
        _operation_change_record(record.candidate[0], candidate_index)
        for record in alignment.records
        if record.classification == "candidate_only" and len(record.candidate) == 1
    ]
    removed = [
        _operation_change_record(record.baseline[0], baseline_index)
        for record in alignment.records
        if record.classification == "baseline_only" and len(record.baseline) == 1
    ]
    ambiguous = [
        record.to_dict()
        for record in alignment.records
        if record.classification in {"ambiguous", "group_matched"}
    ]

    topology_changes = _topology_changes(
        matched,
        baseline_index,
        candidate_index,
    )
    ordering_changes = _ordering_changes(
        matched,
        baseline_index,
        candidate_index,
    )
    value_changes = _value_changes(
        matched,
        baseline_index,
        candidate_index,
    )
    diagnostics = _diagnostic_diff(
        baseline_diagnostics or [],
        candidate_diagnostics or [],
        alignment,
        matched,
    )
    return EvidenceDiff(
        alignment=alignment,
        added_operations=added,
        removed_operations=removed,
        ambiguous_operations=ambiguous,
        topology_changes=topology_changes,
        ordering_changes=ordering_changes,
        value_changes=value_changes,
        diagnostic_diff=diagnostics,
    )


class _BundleIndex:
    def __init__(self, bundle: EvidenceBundle):
        self.bundle = bundle
        self.resources = {item.resource_id: item for item in bundle.resources}
        self.scopes = {item.scope_id: item for item in bundle.instrumentation_scopes}
        self.by_identity: dict[tuple[str | None, str], list[SpanEvidence]] = defaultdict(list)
        for span in bundle.spans:
            self.by_identity[(span.trace_id, span.span_id)].append(span)

    def resolve_reference(self, reference: OperationReference) -> SpanEvidence | None:
        spans = self.by_identity.get((reference.trace_id, reference.span_id), [])
        if len(spans) != 1:
            return None
        return spans[0]

    def resolve_parent(self, span: SpanEvidence) -> SpanEvidence | None:
        if not span.parent_span_id:
            return None
        parents = self.by_identity.get((span.trace_id, span.parent_span_id), [])
        return parents[0] if len(parents) == 1 else None

    def resolve_link(self, trace_id: str | None, span_id: str | None) -> SpanEvidence | None:
        if not span_id:
            return None
        targets = self.by_identity.get((trace_id, span_id), [])
        return targets[0] if len(targets) == 1 else None

    def service(self, span: SpanEvidence) -> ResourceEvidence | None:
        return self.resources.get(span.resource_id or "")

    def scope(self, span: SpanEvidence) -> InstrumentationScopeEvidence | None:
        return self.scopes.get(span.instrumentation_scope_id or "")

    def clock_domain(self, span: SpanEvidence) -> str | None:
        resource = self.service(span)
        if resource is None:
            return None
        identity = resource.service_identity
        material = {
            "resource_id": span.resource_id,
            "service_namespace": identity.namespace,
            "service_name": identity.name,
            "service_instance_id": identity.instance_id,
        }
        return _stable_key("clock", material)


def _matched_operations(
    alignment: AlignmentResult,
    baseline_index: _BundleIndex,
    candidate_index: _BundleIndex,
) -> list[_MatchedOperation]:
    operations: list[_MatchedOperation] = []
    for record in alignment.records:
        if record.classification != "matched":
            continue
        if len(record.baseline) != 1 or len(record.candidate) != 1:
            continue
        baseline_reference = record.baseline[0]
        candidate_reference = record.candidate[0]
        baseline_span = baseline_index.resolve_reference(baseline_reference)
        candidate_span = candidate_index.resolve_reference(candidate_reference)
        if baseline_span is None or candidate_span is None:
            continue
        operation_key = _operation_key(
            baseline_span,
            baseline_reference,
            baseline_index,
        )
        operations.append(
            _MatchedOperation(
                operation_key=operation_key,
                baseline_reference=baseline_reference,
                candidate_reference=candidate_reference,
                baseline_span=baseline_span,
                candidate_span=candidate_span,
            )
        )
    return sorted(operations, key=lambda item: item.operation_key)


def _operation_key(
    span: SpanEvidence,
    reference: OperationReference,
    index: _BundleIndex,
) -> str:
    parent = index.resolve_parent(span)
    children = [
        child
        for child in index.bundle.spans
        if child.trace_id == span.trace_id and child.parent_span_id == span.span_id
    ]
    linked = [
        index.resolve_link(link.trace_id, link.span_id)
        for link in span.links
    ]
    material = {
        "fingerprint": reference.fingerprint,
        "parent_fingerprint": _span_fingerprint(parent, index),
        "child_fingerprints": sorted(
            value
            for value in (_span_fingerprint(child, index) for child in children)
            if value is not None
        ),
        "linked_fingerprints": sorted(
            value
            for value in (_span_fingerprint(target, index) for target in linked)
            if value is not None
        ),
        "missing_parent": bool(span.parent_span_id and parent is None),
    }
    return _stable_key("operation", material)


def _span_fingerprint(span: SpanEvidence | None, index: _BundleIndex) -> str | None:
    if span is None:
        return None
    resource = index.service(span)
    service = resource.service_identity if resource else None
    return span.fingerprint(service).value


def _operation_change_record(
    reference: OperationReference,
    index: _BundleIndex,
) -> dict[str, Any]:
    span = index.resolve_reference(reference)
    return {
        "operation_key": (
            _operation_key(span, reference, index)
            if span is not None
            else _stable_key("unresolved-operation", reference.to_dict())
        ),
        "operation": reference.to_dict(),
    }


def _topology_changes(
    matched: list[_MatchedOperation],
    baseline_index: _BundleIndex,
    candidate_index: _BundleIndex,
) -> list[TopologyChange]:
    baseline_keys = {
        (item.baseline_span.trace_id, item.baseline_span.span_id): item.operation_key
        for item in matched
    }
    candidate_keys = {
        (item.candidate_span.trace_id, item.candidate_span.span_id): item.operation_key
        for item in matched
    }
    baseline_edges = _topology_edges(baseline_index, baseline_keys)
    candidate_edges = _topology_edges(candidate_index, candidate_keys)
    changes: list[TopologyChange] = []
    for relation in ("parent_child", "link"):
        before = baseline_edges[relation]
        after = candidate_edges[relation]
        for source, target, metadata in sorted(before - after, key=canonical_json):
            changes.append(
                TopologyChange(
                    relation=relation,
                    change="removed",
                    source_operation_key=source,
                    target_operation_key=target,
                    before=json.loads(metadata),
                )
            )
        for source, target, metadata in sorted(after - before, key=canonical_json):
            changes.append(
                TopologyChange(
                    relation=relation,
                    change="added",
                    source_operation_key=source,
                    target_operation_key=target,
                    after=json.loads(metadata),
                )
            )
    return changes


def _topology_edges(
    index: _BundleIndex,
    matched_keys: dict[tuple[str | None, str], str],
) -> dict[str, set[tuple[str, str, str]]]:
    parent_edges: set[tuple[str, str, str]] = set()
    link_edges: set[tuple[str, str, str]] = set()
    for span in index.bundle.spans:
        source = matched_keys.get((span.trace_id, span.span_id))
        if source is None:
            continue
        parent = index.resolve_parent(span)
        if span.parent_span_id:
            target = (
                matched_keys.get((parent.trace_id, parent.span_id))
                if parent is not None
                else None
            )
            if target is None:
                target = _external_endpoint_key(
                    relation="parent",
                    trace_id=span.trace_id,
                    span_id=span.parent_span_id,
                    span=parent,
                    index=index,
                )
            parent_edges.add((target, source, canonical_json({"resolved": parent is not None})))
        for link in span.links:
            linked = index.resolve_link(link.trace_id, link.span_id)
            target = (
                matched_keys.get((linked.trace_id, linked.span_id))
                if linked is not None
                else None
            )
            if target is None:
                target = _external_endpoint_key(
                    relation="link",
                    trace_id=link.trace_id,
                    span_id=link.span_id,
                    span=linked,
                    index=index,
                )
            metadata = {
                "resolved": linked is not None,
                "attributes": _normalize_attributes(link.attributes),
                "trace_state": link.trace_state,
                "flags": link.flags,
            }
            link_edges.add((source, target, canonical_json(metadata)))
    return {"parent_child": parent_edges, "link": link_edges}


def _external_endpoint_key(
    relation: str,
    trace_id: str | None,
    span_id: str | None,
    span: SpanEvidence | None,
    index: _BundleIndex,
) -> str:
    return _stable_key(
        f"{relation}-endpoint",
        {
            "fingerprint": _span_fingerprint(span, index),
            "present": span is not None,
            "trace_id_present": trace_id is not None,
            "span_id_present": span_id is not None,
        },
    )


def _ordering_changes(
    matched: list[_MatchedOperation],
    baseline_index: _BundleIndex,
    candidate_index: _BundleIndex,
) -> list[OrderingChange]:
    changes: list[OrderingChange] = []
    for first, second in combinations(matched, 2):
        baseline_relation, baseline_domain, baseline_uncertainty = _ordering_relation(
            first.baseline_span,
            second.baseline_span,
            baseline_index,
        )
        candidate_relation, candidate_domain, candidate_uncertainty = _ordering_relation(
            first.candidate_span,
            second.candidate_span,
            candidate_index,
        )
        if baseline_relation == candidate_relation:
            continue
        uncertainty = "; ".join(
            value
            for value in (baseline_uncertainty, candidate_uncertainty)
            if value
        ) or None
        changes.append(
            OrderingChange(
                first_operation_key=first.operation_key,
                second_operation_key=second.operation_key,
                before=baseline_relation,
                after=candidate_relation,
                baseline_clock_domain=baseline_domain,
                candidate_clock_domain=candidate_domain,
                uncertainty=uncertainty,
            )
        )
    return changes


def _ordering_relation(
    first: SpanEvidence,
    second: SpanEvidence,
    index: _BundleIndex,
) -> tuple[str, str | None, str | None]:
    first_domain = index.clock_domain(first)
    second_domain = index.clock_domain(second)
    if first_domain is None or second_domain is None or first_domain != second_domain:
        return "unknown", None, "Operations do not share a comparable clock domain."
    values = (
        first.start_time_unix_nano,
        first.end_time_unix_nano,
        second.start_time_unix_nano,
        second.end_time_unix_nano,
    )
    if any(value is None for value in values):
        return "unknown", first_domain, "One or more nanosecond interval boundaries are absent."
    first_start, first_end, second_start, second_end = values
    assert first_start is not None
    assert first_end is not None
    assert second_start is not None
    assert second_end is not None
    if first_start > first_end or second_start > second_end:
        return "unknown", first_domain, "One or more intervals are invalid."
    if first_end <= second_start:
        return "before", first_domain, None
    if second_end <= first_start:
        return "after", first_domain, None
    return "concurrent", first_domain, None


def _value_changes(
    matched: list[_MatchedOperation],
    baseline_index: _BundleIndex,
    candidate_index: _BundleIndex,
) -> list[ValueChange]:
    changes: list[ValueChange] = []
    for item in matched:
        categories = {
            "service": (
                _resource_value(baseline_index.service(item.baseline_span)),
                _resource_value(candidate_index.service(item.candidate_span)),
            ),
            "instrumentation_scope": (
                _scope_value(baseline_index.scope(item.baseline_span)),
                _scope_value(candidate_index.scope(item.candidate_span)),
            ),
            "attributes": (
                _normalize_attributes(item.baseline_span.attributes),
                _normalize_attributes(item.candidate_span.attributes),
            ),
            "events": (
                _normalize_events(item.baseline_span),
                _normalize_events(item.candidate_span),
            ),
            "status": (
                item.baseline_span.status.to_dict() if item.baseline_span.status else None,
                item.candidate_span.status.to_dict() if item.candidate_span.status else None,
            ),
        }
        for category, (before, after) in categories.items():
            if before != after:
                changes.append(
                    ValueChange(
                        operation_key=item.operation_key,
                        category=category,
                        before=before,
                        after=after,
                    )
                )
    return changes


def _resource_value(resource: ResourceEvidence | None) -> Any:
    if resource is None:
        return None
    return {
        "service_identity": resource.service_identity.to_dict(),
        "attributes": _normalize_attributes(resource.attributes),
        "schema_url": resource.schema_url,
        "dropped_attributes_count": resource.dropped_attributes_count,
        "unknown_fields": resource.unknown_fields,
    }


def _scope_value(scope: InstrumentationScopeEvidence | None) -> Any:
    if scope is None:
        return None
    return {
        "name": scope.name,
        "version": scope.version,
        "attributes": _normalize_attributes(scope.attributes),
        "schema_url": scope.schema_url,
        "dropped_attributes_count": scope.dropped_attributes_count,
        "unknown_fields": scope.unknown_fields,
    }


def _normalize_attributes(attributes: list[Any]) -> list[dict[str, Any]]:
    normalized = []
    for attribute in attributes:
        data = attribute.to_dict()
        data.pop("source_index", None)
        normalized.append(data)
    return sorted(normalized, key=canonical_json)


def _normalize_events(span: SpanEvidence) -> list[dict[str, Any]]:
    events = []
    for event in span.events:
        data = event.to_dict()
        data.pop("source_index", None)
        if "attributes" in data:
            data["attributes"] = _normalize_attributes(event.attributes)
        events.append(data)
    return sorted(events, key=canonical_json)


def _diagnostic_diff(
    baseline_diagnostics: list[dict[str, Any]],
    candidate_diagnostics: list[dict[str, Any]],
    alignment: AlignmentResult,
    matched: list[_MatchedOperation],
) -> DiagnosticDiff:
    baseline_map = {
        (item.baseline_span.trace_id, item.baseline_span.span_id): item.operation_key
        for item in matched
    }
    candidate_map = {
        (item.candidate_span.trace_id, item.candidate_span.span_id): item.operation_key
        for item in matched
    }
    ambiguous_baseline = _ambiguous_identities(alignment, "baseline")
    ambiguous_candidate = _ambiguous_identities(alignment, "candidate")
    baseline_normalized, baseline_unresolved = _normalize_diagnostics(
        baseline_diagnostics,
        baseline_map,
        ambiguous_baseline,
        side="baseline",
    )
    candidate_normalized, candidate_unresolved = _normalize_diagnostics(
        candidate_diagnostics,
        candidate_map,
        ambiguous_candidate,
        side="candidate",
    )
    before = {_diagnostic_key(item): item for item in baseline_normalized}
    after = {_diagnostic_key(item): item for item in candidate_normalized}
    added = [after[key] for key in sorted(set(after) - set(before))]
    removed = [before[key] for key in sorted(set(before) - set(after))]
    changed = [
        {"key": key, "before": before[key], "after": after[key]}
        for key in sorted(set(before) & set(after))
        if before[key] != after[key]
    ]
    return DiagnosticDiff(
        added=added,
        removed=removed,
        changed=changed,
        unresolved=[*baseline_unresolved, *candidate_unresolved],
    )


def _ambiguous_identities(
    alignment: AlignmentResult,
    side: str,
) -> set[tuple[str | None, str]]:
    identities: set[tuple[str | None, str]] = set()
    for record in alignment.records:
        if record.classification not in {"ambiguous", "group_matched"}:
            continue
        references = record.baseline if side == "baseline" else record.candidate
        identities.update((item.trace_id, item.span_id) for item in references)
    return identities


def _normalize_diagnostics(
    diagnostics: list[dict[str, Any]],
    operation_map: dict[tuple[str | None, str], str],
    ambiguous: set[tuple[str | None, str]],
    side: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    normalized: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    for diagnostic in diagnostics:
        identity = (
            diagnostic.get("trace_id"),
            str(diagnostic.get("target_span_id") or ""),
        )
        operation_key = operation_map.get(identity)
        if operation_key is None:
            unresolved.append(
                {
                    "side": side,
                    "reason": (
                        "ambiguous_operation"
                        if identity in ambiguous
                        else "unaligned_operation"
                    ),
                    "diagnostic": diagnostic,
                }
            )
            continue
        item = dict(diagnostic)
        item.pop("trace_id", None)
        item.pop("target_span_id", None)
        item["operation_key"] = operation_key
        normalized.append(item)
    return sorted(normalized, key=canonical_json), sorted(unresolved, key=canonical_json)


def _diagnostic_key(diagnostic: dict[str, Any]) -> str:
    return canonical_json(
        {
            "operation_key": diagnostic.get("operation_key"),
            "failure_type": diagnostic.get("failure_type"),
        }
    )


def _stable_key(namespace: str, value: Any) -> str:
    digest = hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()
    return f"wdif.{namespace}.v1:{digest}"
