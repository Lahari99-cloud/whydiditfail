from __future__ import annotations

from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

from wdif.evidence import (
    EvidenceBundle,
    ServiceIdentity,
    SpanEvidence,
    canonical_json,
    identity_attributes,
    normalize_name,
)

ALIGNMENT_SCHEMA_VERSION = "wdif.alignment.v1"
ALIGNMENT_ALGORITHM_VERSION = "wdif.semantic-alignment.v1"

MATCH_THRESHOLD = 0.68
AMBIGUITY_MARGIN = 0.08


@dataclass(frozen=True)
class OperationReference:
    trace_id: str | None
    span_id: str
    fingerprint: str
    operation_type: str
    service_identity: dict[str, Any]
    span_kind: str | None
    normalized_name: str

    def semantic_key(self) -> tuple[str, ...]:
        return (
            self.fingerprint,
            canonical_json(self.service_identity),
            self.operation_type,
            self.span_kind or "",
            self.normalized_name,
            self.trace_id or "",
            self.span_id,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "fingerprint": self.fingerprint,
            "operation_type": self.operation_type,
            "service_identity": self.service_identity,
            "span_kind": self.span_kind,
            "normalized_name": self.normalized_name,
        }


@dataclass(frozen=True)
class CandidateMatch:
    baseline: OperationReference
    candidate: OperationReference
    score: float
    score_components: dict[str, float]

    def to_dict(self) -> dict[str, Any]:
        return {
            "baseline": self.baseline.to_dict(),
            "candidate": self.candidate.to_dict(),
            "score": self.score,
            "score_components": self.score_components,
        }


@dataclass(frozen=True)
class AlignmentRecord:
    classification: str
    baseline: list[OperationReference] = field(default_factory=list)
    candidate: list[OperationReference] = field(default_factory=list)
    confidence: float = 0.0
    evidence: list[str] = field(default_factory=list)
    ambiguity_reason: str | None = None

    def sort_key(self) -> tuple[Any, ...]:
        order = {
            "matched": 0,
            "group_matched": 1,
            "ambiguous": 2,
            "baseline_only": 3,
            "candidate_only": 4,
        }
        return (
            order[self.classification],
            tuple(item.semantic_key() for item in self.baseline),
            tuple(item.semantic_key() for item in self.candidate),
            self.ambiguity_reason or "",
        )

    def to_dict(self) -> dict[str, Any]:
        data = {
            "classification": self.classification,
            "baseline": [item.to_dict() for item in self.baseline],
            "candidate": [item.to_dict() for item in self.candidate],
            "confidence": round(self.confidence, 6),
            "evidence": list(self.evidence),
        }
        if self.ambiguity_reason:
            data["ambiguity_reason"] = self.ambiguity_reason
        return data


@dataclass(frozen=True)
class AlignmentResult:
    records: list[AlignmentRecord]
    candidate_pairs: list[CandidateMatch]
    schema_version: str = ALIGNMENT_SCHEMA_VERSION
    algorithm_version: str = ALIGNMENT_ALGORITHM_VERSION

    def canonical_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "algorithm_version": self.algorithm_version,
            "records": [
                record.to_dict()
                for record in sorted(self.records, key=lambda item: item.sort_key())
            ],
            "candidate_pairs": [
                pair.to_dict()
                for pair in sorted(
                    self.candidate_pairs,
                    key=lambda item: (
                        item.baseline.semantic_key(),
                        item.candidate.semantic_key(),
                    ),
                )
            ],
            "summary": dict(
                sorted(Counter(record.classification for record in self.records).items())
            ),
        }

    def canonical_json(self) -> str:
        return canonical_json(self.canonical_dict())

    def canonical_bytes(self) -> bytes:
        return self.canonical_json().encode("utf-8")


@dataclass(frozen=True)
class _Node:
    index: int
    span: SpanEvidence
    reference: OperationReference
    service_identity: ServiceIdentity
    stable_attributes: dict[str, Any]
    parent_fingerprints: tuple[str, ...]
    child_fingerprints: tuple[str, ...]
    linked_fingerprints: tuple[str, ...]
    missing_parent: bool

    def neighborhood_key(self) -> tuple[Any, ...]:
        return (
            self.parent_fingerprints,
            self.child_fingerprints,
            self.linked_fingerprints,
            self.missing_parent,
        )


def generate_candidates(
    baseline: EvidenceBundle,
    candidate: EvidenceBundle,
) -> list[CandidateMatch]:
    baseline_nodes = _build_nodes(baseline)
    candidate_nodes = _build_nodes(candidate)
    pairs: list[CandidateMatch] = []

    candidate_index: dict[tuple[str, str, str], list[_Node]] = defaultdict(list)
    for node in candidate_nodes:
        candidate_index[_coarse_key(node)].append(node)

    for baseline_node in baseline_nodes:
        pool = candidate_index.get(_coarse_key(baseline_node), [])
        if not pool:
            pool = [
                node
                for node in candidate_nodes
                if _compatible(baseline_node, node)
            ]
        for candidate_node in pool:
            if not _compatible(baseline_node, candidate_node):
                continue
            score, components = _score_pair(baseline_node, candidate_node)
            if score >= MATCH_THRESHOLD:
                pairs.append(
                    CandidateMatch(
                        baseline=baseline_node.reference,
                        candidate=candidate_node.reference,
                        score=score,
                        score_components=components,
                    )
                )
    return sorted(
        pairs,
        key=lambda pair: (
            pair.baseline.semantic_key(),
            pair.candidate.semantic_key(),
        ),
    )


def align_evidence(
    baseline: EvidenceBundle,
    candidate: EvidenceBundle,
) -> AlignmentResult:
    baseline_nodes = _build_nodes(baseline)
    candidate_nodes = _build_nodes(candidate)
    node_candidates = _generate_node_candidates(baseline_nodes, candidate_nodes)

    unmatched_baseline = {node.index for node in baseline_nodes}
    unmatched_candidate = {node.index for node in candidate_nodes}
    records: list[AlignmentRecord] = []

    baseline_by_fp = _group_by_fingerprint(baseline_nodes)
    candidate_by_fp = _group_by_fingerprint(candidate_nodes)
    for fingerprint in sorted(set(baseline_by_fp) & set(candidate_by_fp)):
        left = [
            node for node in baseline_by_fp[fingerprint]
            if node.index in unmatched_baseline
        ]
        right = [
            node for node in candidate_by_fp[fingerprint]
            if node.index in unmatched_candidate
        ]
        if not left or not right:
            continue
        _resolve_exact_fingerprint_group(
            left,
            right,
            unmatched_baseline,
            unmatched_candidate,
            records,
        )

    _resolve_mutual_best(
        baseline_nodes,
        candidate_nodes,
        node_candidates,
        unmatched_baseline,
        unmatched_candidate,
        records,
    )

    _resolve_remaining_components(
        baseline_nodes,
        candidate_nodes,
        node_candidates,
        unmatched_baseline,
        unmatched_candidate,
        records,
    )

    for index in sorted(
        unmatched_baseline,
        key=lambda item: baseline_nodes[item].reference.semantic_key(),
    ):
        records.append(
            AlignmentRecord(
                classification="baseline_only",
                baseline=[baseline_nodes[index].reference],
                confidence=1.0,
                evidence=["No compatible candidate operation met the alignment threshold."],
            )
        )
    for index in sorted(
        unmatched_candidate,
        key=lambda item: candidate_nodes[item].reference.semantic_key(),
    ):
        records.append(
            AlignmentRecord(
                classification="candidate_only",
                candidate=[candidate_nodes[index].reference],
                confidence=1.0,
                evidence=["No compatible baseline operation met the alignment threshold."],
            )
        )

    public_candidates = [
        CandidateMatch(
            baseline=baseline_nodes[left].reference,
            candidate=candidate_nodes[right].reference,
            score=score,
            score_components=components,
        )
        for (left, right), (score, components) in node_candidates.items()
    ]
    return AlignmentResult(records=records, candidate_pairs=public_candidates)


def _resolve_exact_fingerprint_group(
    left: list[_Node],
    right: list[_Node],
    unmatched_baseline: set[int],
    unmatched_candidate: set[int],
    records: list[AlignmentRecord],
) -> None:
    left_by_neighborhood = _group_by_neighborhood(left)
    right_by_neighborhood = _group_by_neighborhood(right)

    for neighborhood in sorted(
        set(left_by_neighborhood) | set(right_by_neighborhood),
        key=canonical_json,
    ):
        baseline_group = [
            node for node in left_by_neighborhood.get(neighborhood, [])
            if node.index in unmatched_baseline
        ]
        candidate_group = [
            node for node in right_by_neighborhood.get(neighborhood, [])
            if node.index in unmatched_candidate
        ]
        if not baseline_group or not candidate_group:
            continue
        baseline_group = _sort_nodes(baseline_group)
        candidate_group = _sort_nodes(candidate_group)

        if len(baseline_group) == 1 and len(candidate_group) == 1:
            _accept_pair(
                baseline_group[0],
                candidate_group[0],
                unmatched_baseline,
                unmatched_candidate,
                records,
                confidence=1.0,
                evidence=[
                    "Exact operation fingerprint match.",
                    "Equivalent parent/child/link neighborhood.",
                ],
            )
            continue

        classification = (
            "ambiguous"
            if len(baseline_group) == len(candidate_group)
            else "group_matched"
        )
        reason = (
            "Indistinguishable duplicate operations have equal identity and neighborhood evidence."
            if classification == "ambiguous"
            else "Equivalent operation group changed cardinality; individual correspondence is undefined."
        )
        records.append(
            AlignmentRecord(
                classification=classification,
                baseline=[node.reference for node in baseline_group],
                candidate=[node.reference for node in candidate_group],
                confidence=1.0 if classification == "group_matched" else 0.0,
                evidence=[
                    "All operations share an exact operation fingerprint.",
                    "All operations share an equivalent structural neighborhood.",
                    "No timestamps or source order were used to assign occurrence identity.",
                ],
                ambiguity_reason=reason,
            )
        )
        unmatched_baseline.difference_update(node.index for node in baseline_group)
        unmatched_candidate.difference_update(node.index for node in candidate_group)


def _resolve_mutual_best(
    baseline_nodes: list[_Node],
    candidate_nodes: list[_Node],
    candidates: dict[tuple[int, int], tuple[float, dict[str, float]]],
    unmatched_baseline: set[int],
    unmatched_candidate: set[int],
    records: list[AlignmentRecord],
) -> None:
    while True:
        accepted: list[tuple[int, int, float, dict[str, float]]] = []
        for baseline_index in sorted(unmatched_baseline):
            options = sorted(
                [
                    (right, score, components)
                    for (left, right), (score, components) in candidates.items()
                    if left == baseline_index and right in unmatched_candidate
                ],
                key=lambda item: (
                    -item[1],
                    candidate_nodes[item[0]].reference.semantic_key(),
                ),
            )
            if not options:
                continue
            right, score, components = options[0]
            baseline_margin = score - (options[1][1] if len(options) > 1 else 0.0)
            reverse = sorted(
                [
                    (left, reverse_score)
                    for (left, candidate_index), (reverse_score, _) in candidates.items()
                    if candidate_index == right and left in unmatched_baseline
                ],
                key=lambda item: (
                    -item[1],
                    baseline_nodes[item[0]].reference.semantic_key(),
                ),
            )
            if not reverse or reverse[0][0] != baseline_index:
                continue
            candidate_margin = score - (reverse[1][1] if len(reverse) > 1 else 0.0)
            if baseline_margin < AMBIGUITY_MARGIN or candidate_margin < AMBIGUITY_MARGIN:
                continue
            accepted.append((baseline_index, right, score, components))

        if not accepted:
            return
        used_left: set[int] = set()
        used_right: set[int] = set()
        for left, right, score, components in sorted(
            accepted,
            key=lambda item: (
                baseline_nodes[item[0]].reference.semantic_key(),
                candidate_nodes[item[1]].reference.semantic_key(),
            ),
        ):
            if left in used_left or right in used_right:
                continue
            if left not in unmatched_baseline or right not in unmatched_candidate:
                continue
            _accept_pair(
                baseline_nodes[left],
                candidate_nodes[right],
                unmatched_baseline,
                unmatched_candidate,
                records,
                confidence=score,
                evidence=_score_evidence(components),
            )
            used_left.add(left)
            used_right.add(right)


def _resolve_remaining_components(
    baseline_nodes: list[_Node],
    candidate_nodes: list[_Node],
    candidates: dict[tuple[int, int], tuple[float, dict[str, float]]],
    unmatched_baseline: set[int],
    unmatched_candidate: set[int],
    records: list[AlignmentRecord],
) -> None:
    adjacency_left: dict[int, set[int]] = defaultdict(set)
    adjacency_right: dict[int, set[int]] = defaultdict(set)
    for left, right in candidates:
        if left in unmatched_baseline and right in unmatched_candidate:
            adjacency_left[left].add(right)
            adjacency_right[right].add(left)

    visited_left: set[int] = set()
    for start in sorted(unmatched_baseline):
        if start in visited_left or not adjacency_left.get(start):
            continue
        queue: deque[tuple[str, int]] = deque([("left", start)])
        component_left: set[int] = set()
        component_right: set[int] = set()
        while queue:
            side, index = queue.popleft()
            if side == "left":
                if index in component_left:
                    continue
                component_left.add(index)
                visited_left.add(index)
                queue.extend(("right", value) for value in adjacency_left.get(index, set()))
            else:
                if index in component_right:
                    continue
                component_right.add(index)
                queue.extend(("left", value) for value in adjacency_right.get(index, set()))

        if not component_left or not component_right:
            continue
        left_nodes = _sort_nodes([baseline_nodes[index] for index in component_left])
        right_nodes = _sort_nodes([candidate_nodes[index] for index in component_right])
        records.append(
            AlignmentRecord(
                classification="ambiguous",
                baseline=[node.reference for node in left_nodes],
                candidate=[node.reference for node in right_nodes],
                confidence=0.0,
                evidence=[
                    "Multiple compatible assignments remain above the alignment threshold.",
                    "No candidate has a deterministic mutual-best score margin.",
                    "No timestamps, status, errors, outputs, token counts, or diagnostics were used.",
                ],
                ambiguity_reason="Candidate component has more than one defensible assignment.",
            )
        )
        unmatched_baseline.difference_update(component_left)
        unmatched_candidate.difference_update(component_right)


def _accept_pair(
    baseline: _Node,
    candidate: _Node,
    unmatched_baseline: set[int],
    unmatched_candidate: set[int],
    records: list[AlignmentRecord],
    confidence: float,
    evidence: list[str],
) -> None:
    records.append(
        AlignmentRecord(
            classification="matched",
            baseline=[baseline.reference],
            candidate=[candidate.reference],
            confidence=confidence,
            evidence=evidence,
        )
    )
    unmatched_baseline.discard(baseline.index)
    unmatched_candidate.discard(candidate.index)


def _generate_node_candidates(
    baseline_nodes: list[_Node],
    candidate_nodes: list[_Node],
) -> dict[tuple[int, int], tuple[float, dict[str, float]]]:
    pairs: dict[tuple[int, int], tuple[float, dict[str, float]]] = {}
    coarse_index: dict[tuple[str, str, str], list[_Node]] = defaultdict(list)
    for node in candidate_nodes:
        coarse_index[_coarse_key(node)].append(node)
    for baseline in baseline_nodes:
        pool = coarse_index.get(_coarse_key(baseline), [])
        if not pool:
            pool = [node for node in candidate_nodes if _compatible(baseline, node)]
        for candidate in pool:
            if not _compatible(baseline, candidate):
                continue
            score, components = _score_pair(baseline, candidate)
            if score >= MATCH_THRESHOLD:
                pairs[(baseline.index, candidate.index)] = (score, components)
    return pairs


def _build_nodes(bundle: EvidenceBundle) -> list[_Node]:
    resources = {resource.resource_id: resource for resource in bundle.resources}
    ordered_spans = sorted(
        bundle.spans,
        key=lambda span: (
            span.trace_id or "",
            span.span_id,
            span.fingerprint(
                resources[span.resource_id].service_identity
                if span.resource_id in resources
                else None
            ).value,
            normalize_name(span.name),
        ),
    )
    preliminary: list[tuple[SpanEvidence, ServiceIdentity, OperationReference]] = []
    by_identity: dict[tuple[str | None, str], list[int]] = defaultdict(list)
    for index, span in enumerate(ordered_spans):
        service = (
            resources[span.resource_id].service_identity
            if span.resource_id in resources
            else ServiceIdentity()
        )
        fingerprint = span.fingerprint(service)
        reference = OperationReference(
            trace_id=span.trace_id,
            span_id=span.span_id,
            fingerprint=fingerprint.value,
            operation_type=span.operation_type(),
            service_identity=service.logical_key(),
            span_kind=span.kind,
            normalized_name=normalize_name(span.name),
        )
        preliminary.append((span, service, reference))
        by_identity[(span.trace_id, span.span_id)].append(index)

    children: dict[int, list[int]] = defaultdict(list)
    parent: dict[int, int] = {}
    missing_parent: set[int] = set()
    for index, (span, _, _) in enumerate(preliminary):
        if not span.parent_span_id:
            continue
        possible_parents = by_identity.get((span.trace_id, span.parent_span_id), [])
        if len(possible_parents) == 1:
            parent[index] = possible_parents[0]
            children[possible_parents[0]].append(index)
        else:
            missing_parent.add(index)

    linked: dict[int, list[int]] = defaultdict(list)
    for index, (span, _, _) in enumerate(preliminary):
        for link in span.links:
            possible_targets = by_identity.get((link.trace_id, link.span_id or ""), [])
            if len(possible_targets) == 1:
                linked[index].append(possible_targets[0])

    nodes: list[_Node] = []
    for index, (span, service, reference) in enumerate(preliminary):
        parent_fingerprints = (
            (preliminary[parent[index]][2].fingerprint,)
            if index in parent
            else ()
        )
        child_fingerprints = tuple(
            sorted(preliminary[child][2].fingerprint for child in children.get(index, []))
        )
        linked_fingerprints = tuple(
            sorted(preliminary[target][2].fingerprint for target in linked.get(index, []))
        )
        nodes.append(
            _Node(
                index=index,
                span=span,
                reference=reference,
                service_identity=service,
                stable_attributes=identity_attributes(span.attributes),
                parent_fingerprints=parent_fingerprints,
                child_fingerprints=child_fingerprints,
                linked_fingerprints=linked_fingerprints,
                missing_parent=index in missing_parent,
            )
        )
    return nodes


def _coarse_key(node: _Node) -> tuple[str, str, str]:
    service = node.reference.service_identity
    return (
        node.reference.operation_type,
        str(service.get("namespace") or ""),
        str(service.get("name") or ""),
    )


def _compatible(left: _Node, right: _Node) -> bool:
    if (
        left.reference.operation_type != "unknown"
        and right.reference.operation_type != "unknown"
        and left.reference.operation_type != right.reference.operation_type
    ):
        return False
    left_service = left.reference.service_identity
    right_service = right.reference.service_identity
    for key in ("namespace", "name"):
        if left_service.get(key) and right_service.get(key) and left_service[key] != right_service[key]:
            return False
    if (
        left.reference.span_kind
        and right.reference.span_kind
        and left.reference.span_kind != right.reference.span_kind
    ):
        return False
    return True


def _score_pair(left: _Node, right: _Node) -> tuple[float, dict[str, float]]:
    components = {
        "operation_fingerprint": float(
            left.reference.fingerprint == right.reference.fingerprint
        ),
        "service_identity": _mapping_similarity(
            left.reference.service_identity,
            right.reference.service_identity,
        ),
        "operation_type": float(
            left.reference.operation_type == right.reference.operation_type
        ),
        "span_kind": _optional_equality(
            left.reference.span_kind,
            right.reference.span_kind,
        ),
        "normalized_name": float(
            left.reference.normalized_name == right.reference.normalized_name
        ),
        "stable_attributes": _mapping_similarity(
            left.stable_attributes,
            right.stable_attributes,
        ),
        "parent_neighborhood": _multiset_similarity(
            left.parent_fingerprints,
            right.parent_fingerprints,
        )
        * float(left.missing_parent == right.missing_parent),
        "child_neighborhood": _multiset_similarity(
            left.child_fingerprints,
            right.child_fingerprints,
        ),
        "linked_neighborhood": _multiset_similarity(
            left.linked_fingerprints,
            right.linked_fingerprints,
        ),
    }
    weights = {
        "operation_fingerprint": 0.20,
        "service_identity": 0.15,
        "operation_type": 0.15,
        "span_kind": 0.10,
        "normalized_name": 0.10,
        "stable_attributes": 0.10,
        "parent_neighborhood": 0.08,
        "child_neighborhood": 0.08,
        "linked_neighborhood": 0.04,
    }
    score = sum(components[name] * weight for name, weight in weights.items())
    return round(score, 6), components


def _mapping_similarity(left: dict[str, Any], right: dict[str, Any]) -> float:
    if not left and not right:
        return 1.0
    keys = set(left) | set(right)
    if not keys:
        return 1.0
    matches = sum(
        1
        for key in keys
        if key in left and key in right and left[key] == right[key]
    )
    return matches / len(keys)


def _multiset_similarity(left: tuple[str, ...], right: tuple[str, ...]) -> float:
    if not left and not right:
        return 1.0
    left_counts = Counter(left)
    right_counts = Counter(right)
    intersection = sum((left_counts & right_counts).values())
    union = sum((left_counts | right_counts).values())
    return intersection / union if union else 1.0


def _optional_equality(left: str | None, right: str | None) -> float:
    if left is None and right is None:
        return 1.0
    return float(left == right)


def _group_by_fingerprint(nodes: list[_Node]) -> dict[str, list[_Node]]:
    groups: dict[str, list[_Node]] = defaultdict(list)
    for node in nodes:
        groups[node.reference.fingerprint].append(node)
    return groups


def _group_by_neighborhood(nodes: list[_Node]) -> dict[tuple[Any, ...], list[_Node]]:
    groups: dict[tuple[Any, ...], list[_Node]] = defaultdict(list)
    for node in nodes:
        groups[node.neighborhood_key()].append(node)
    return groups


def _sort_nodes(nodes: list[_Node]) -> list[_Node]:
    return sorted(nodes, key=lambda node: node.reference.semantic_key())


def _score_evidence(components: dict[str, float]) -> list[str]:
    labels = {
        "operation_fingerprint": "operation fingerprint",
        "service_identity": "logical service identity",
        "operation_type": "operation type",
        "span_kind": "span kind",
        "normalized_name": "normalized span name",
        "stable_attributes": "stable semantic attributes",
        "parent_neighborhood": "parent neighborhood",
        "child_neighborhood": "child neighborhood",
        "linked_neighborhood": "linked-operation neighborhood",
    }
    return [
        f"Equivalent {labels[name]}."
        for name, value in components.items()
        if value == 1.0
    ]
