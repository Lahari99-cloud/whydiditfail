from __future__ import annotations

import argparse
import copy
import hashlib
import json
import platform
import random
import sys
from collections import Counter
from pathlib import Path
from time import perf_counter
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from wdif import EvidenceBundle, align_evidence, diff_evidence
from wdif.replay import EvidenceSnapshotEngine, ReplayEngine

REPORT_SCHEMA_VERSION = "wdif.benchmark-report.v1"
RUNNER_VERSION = "wdif.correctness-benchmark.v1"


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _bundle(payload: dict[str, Any]) -> EvidenceBundle:
    return EvidenceBundle.from_payload(payload)


def _reference_pair(record: Any) -> tuple[str, str] | None:
    if record.classification != "matched":
        return None
    if len(record.baseline) != 1 or len(record.candidate) != 1:
        return None
    return record.baseline[0].span_id, record.candidate[0].span_id


def _group_key(record: Any) -> tuple[tuple[str, ...], tuple[str, ...]]:
    return (
        tuple(sorted(item.span_id for item in record.baseline)),
        tuple(sorted(item.span_id for item in record.candidate)),
    )


def _truth_group(item: dict[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    return (
        tuple(sorted(item["baseline_span_ids"])),
        tuple(sorted(item["candidate_span_ids"])),
    )


def _fingerprints(bundle: EvidenceBundle) -> dict[str, str]:
    resources = {item.resource_id: item for item in bundle.resources}
    return {
        span.span_id: span.fingerprint(
            resources[span.resource_id].service_identity
            if span.resource_id in resources
            else None
        ).value
        for span in bundle.spans
    }


def _stable_diff_trials(
    baseline_payload: dict[str, Any],
    candidate_payload: dict[str, Any],
    expected: bytes,
    trials: int,
) -> tuple[int, list[int]]:
    passed = 0
    failed_seeds = []
    for seed in range(trials):
        baseline = copy.deepcopy(baseline_payload)
        candidate = copy.deepcopy(candidate_payload)
        random.Random(seed).shuffle(baseline["spans"])
        random.Random(seed + 10_000).shuffle(candidate["spans"])
        actual = diff_evidence(_bundle(baseline), _bundle(candidate)).canonical_bytes()
        if actual == expected:
            passed += 1
        else:
            failed_seeds.append(seed)
    return passed, failed_seeds


def _replay_runs(bundle: EvidenceBundle, repeats: int) -> tuple[int, list[str]]:
    snapshot = EvidenceSnapshotEngine().capture_roots(
        bundle.to_trace_roots(),
        trace_source="wdif-correctness-corpus",
    )
    engine = ReplayEngine()
    expected_diagnostics: list[dict[str, Any]] | None = None
    passed = 0
    failures = []
    for index in range(repeats):
        result = engine.replay(snapshot)
        stable = (
            result.matches_original
            and result.snapshot_hash_valid
            and result.determinism_manifest_valid
            and (
                expected_diagnostics is None
                or result.replay_diagnostics == expected_diagnostics
            )
        )
        if expected_diagnostics is None:
            expected_diagnostics = result.replay_diagnostics
        if stable:
            passed += 1
        else:
            failures.append(f"replay {index} did not preserve snapshot diagnostics")
    return passed, failures


def run_case(case_dir: Path, order_trials: int, replay_repeats: int) -> dict[str, Any]:
    baseline_payload = _load(case_dir / "baseline.json")
    candidate_payload = _load(case_dir / "candidate.json")
    truth = _load(case_dir / "truth.json")
    baseline = _bundle(baseline_payload)
    candidate = _bundle(candidate_payload)

    started = perf_counter()
    alignment = align_evidence(baseline, candidate)
    alignment_seconds = perf_counter() - started
    started = perf_counter()
    evidence_diff = diff_evidence(baseline, candidate)
    diff_seconds = perf_counter() - started

    expected_pairs = {
        (item["baseline_span_id"], item["candidate_span_id"])
        for item in truth["expected_pairs"]
    }
    accepted_pairs = {
        pair
        for record in alignment.records
        if (pair := _reference_pair(record)) is not None
    }
    true_pairs = accepted_pairs & expected_pairs
    false_pairs = accepted_pairs - expected_pairs
    missed_pairs = expected_pairs - accepted_pairs

    expected_ambiguous = {
        _truth_group(item) for item in truth["expected_ambiguous_groups"]
    }
    actual_ambiguous = {
        _group_key(record)
        for record in alignment.records
        if record.classification == "ambiguous"
    }
    expected_groups = {
        _truth_group(item) for item in truth["expected_group_matches"]
    }
    actual_groups = {
        _group_key(record)
        for record in alignment.records
        if record.classification == "group_matched"
    }
    expected_baseline_only = set(truth["expected_baseline_only"])
    actual_baseline_only = {
        record.baseline[0].span_id
        for record in alignment.records
        if record.classification == "baseline_only" and len(record.baseline) == 1
    }
    expected_candidate_only = set(truth["expected_candidate_only"])
    actual_candidate_only = {
        record.candidate[0].span_id
        for record in alignment.records
        if record.classification == "candidate_only" and len(record.candidate) == 1
    }

    baseline_fingerprints = _fingerprints(baseline)
    candidate_fingerprints = _fingerprints(candidate)
    fingerprint_checks = 0
    fingerprint_passes = 0
    for group in truth["fingerprint_equivalent_groups"]:
        values = {
            baseline_fingerprints[span_id]
            for span_id in group["baseline_span_ids"]
        } | {
            candidate_fingerprints[span_id]
            for span_id in group["candidate_span_ids"]
        }
        fingerprint_checks += 1
        fingerprint_passes += int(len(values) == 1)

    false_equivalence_probes = 0
    fingerprint_collisions = 0
    for item in truth["distinct_fingerprint_pairs"]:
        left = (
            baseline_fingerprints
            if item["left_side"] == "baseline"
            else candidate_fingerprints
        )
        right = (
            baseline_fingerprints
            if item["right_side"] == "baseline"
            else candidate_fingerprints
        )
        false_equivalence_probes += 1
        fingerprint_collisions += int(
            left[item["left_span_id"]] == right[item["right_span_id"]]
        )

    canonical_diff = evidence_diff.canonical_bytes()
    stable_trials, unstable_seeds = _stable_diff_trials(
        baseline_payload,
        candidate_payload,
        canonical_diff,
        order_trials,
    )
    baseline_replays, baseline_replay_failures = _replay_runs(
        baseline,
        replay_repeats,
    )
    candidate_replays, candidate_replay_failures = _replay_runs(
        candidate,
        replay_repeats,
    )

    diff_summary = evidence_diff.canonical_dict()["summary"]
    diff_expectations = truth["expected_diff_summary"]
    failed_diff_expectations = {
        key: {"expected": expected, "actual": diff_summary.get(key)}
        for key, expected in diff_expectations.items()
        if diff_summary.get(key) != expected
    }
    classifications = Counter(record.classification for record in alignment.records)
    ambiguous_operations = sum(
        len(record.baseline) + len(record.candidate)
        for record in alignment.records
        if record.classification in {"ambiguous", "group_matched"}
    )
    operation_count = len(baseline.spans) + len(candidate.spans)
    failures = []
    if false_pairs:
        failures.append(f"false accepted pairs: {sorted(false_pairs)}")
    if missed_pairs:
        failures.append(f"missed expected pairs: {sorted(missed_pairs)}")
    if actual_ambiguous != expected_ambiguous:
        failures.append("ambiguous groups differ from ground truth")
    if actual_groups != expected_groups:
        failures.append("group matches differ from ground truth")
    if actual_baseline_only != expected_baseline_only:
        failures.append("baseline-only operations differ from ground truth")
    if actual_candidate_only != expected_candidate_only:
        failures.append("candidate-only operations differ from ground truth")
    if failed_diff_expectations:
        failures.append("diff summary differs from ground truth")
    if fingerprint_passes != fingerprint_checks:
        failures.append("fingerprint invariance failure")
    if fingerprint_collisions:
        failures.append("distinct operations produced equivalent fingerprints")
    if unstable_seeds:
        failures.append("diff output changed under input reordering")
    failures.extend(baseline_replay_failures)
    failures.extend(candidate_replay_failures)

    return {
        "case_id": truth["case_id"],
        "category": truth["category"],
        "description": truth["description"],
        "passed": not failures,
        "failures": failures,
        "counts": {
            "baseline_operations": len(baseline.spans),
            "candidate_operations": len(candidate.spans),
            "expected_pairs": len(expected_pairs),
            "accepted_pairs": len(accepted_pairs),
            "true_pairs": len(true_pairs),
            "false_pairs": len(false_pairs),
            "missed_pairs": len(missed_pairs),
            "ambiguous_operations": ambiguous_operations,
            "total_operations": operation_count,
            "fingerprint_checks": fingerprint_checks,
            "fingerprint_passes": fingerprint_passes,
            "false_equivalence_probes": false_equivalence_probes,
            "fingerprint_collisions": fingerprint_collisions,
            "diff_determinism_trials": order_trials,
            "diff_determinism_passes": stable_trials,
            "replay_attempts": replay_repeats * 2,
            "replay_passes": baseline_replays + candidate_replays,
        },
        "alignment_classifications": dict(sorted(classifications.items())),
        "diff_summary": diff_summary,
        "failed_diff_expectations": failed_diff_expectations,
        "unstable_order_seeds": unstable_seeds,
        "timings": {
            "alignment_seconds": round(alignment_seconds, 6),
            "diff_seconds": round(diff_seconds, 6),
        },
    }


def _ratio(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 6) if denominator else 1.0


def _corpus_hash(corpus: Path, manifest: dict[str, Any]) -> str:
    digest = hashlib.sha256()
    digest.update(json.dumps(manifest, sort_keys=True).encode("utf-8"))
    for entry in manifest["cases"]:
        for name in ("baseline.json", "candidate.json", "truth.json"):
            digest.update((corpus / entry["path"] / name).read_bytes())
    return digest.hexdigest()


def run_benchmark(
    corpus: Path,
    order_trials: int = 10,
    replay_repeats: int = 3,
) -> dict[str, Any]:
    manifest = _load(corpus / "manifest.json")
    cases = [
        run_case(corpus / entry["path"], order_trials, replay_repeats)
        for entry in manifest["cases"]
    ]
    totals: Counter[str] = Counter()
    for case in cases:
        totals.update(case["counts"])

    metrics = {
        "alignment_precision": _ratio(totals["true_pairs"], totals["accepted_pairs"]),
        "alignment_recall": _ratio(totals["true_pairs"], totals["expected_pairs"]),
        "ambiguity_rate": _ratio(
            totals["ambiguous_operations"],
            totals["total_operations"],
        ),
        "false_equivalence_rate": _ratio(
            totals["false_pairs"],
            totals["accepted_pairs"],
        ),
        "fingerprint_invariance_rate": _ratio(
            totals["fingerprint_passes"],
            totals["fingerprint_checks"],
        ),
        "fingerprint_false_equivalence_rate": _ratio(
            totals["fingerprint_collisions"],
            totals["false_equivalence_probes"],
        ),
        "diff_determinism": _ratio(
            totals["diff_determinism_passes"],
            totals["diff_determinism_trials"],
        ),
        "replay_determinism": _ratio(
            totals["replay_passes"],
            totals["replay_attempts"],
        ),
        "case_pass_rate": _ratio(
            sum(int(case["passed"]) for case in cases),
            len(cases),
        ),
    }
    passed = (
        metrics["alignment_precision"] == 1.0
        and metrics["false_equivalence_rate"] == 0.0
        and metrics["fingerprint_invariance_rate"] == 1.0
        and metrics["fingerprint_false_equivalence_rate"] == 0.0
        and metrics["diff_determinism"] == 1.0
        and metrics["replay_determinism"] == 1.0
        and metrics["case_pass_rate"] == 1.0
    )
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "runner_version": RUNNER_VERSION,
        "corpus": {
            "schema_version": manifest["schema_version"],
            "seed": manifest["seed"],
            "case_count": manifest["case_count"],
            "sha256": _corpus_hash(corpus, manifest),
        },
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
        },
        "configuration": {
            "order_trials_per_case": order_trials,
            "replay_repeats_per_side": replay_repeats,
        },
        "passed": passed,
        "metrics": metrics,
        "totals": dict(sorted(totals.items())),
        "cases": cases,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the WDIF correctness benchmark.")
    parser.add_argument(
        "--corpus",
        type=Path,
        default=Path("benchmarks/corpus/v1"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("reports/correctness-benchmark.json"),
    )
    parser.add_argument("--order-trials", type=int, default=10)
    parser.add_argument("--replay-repeats", type=int, default=3)
    args = parser.parse_args()

    report = run_benchmark(
        args.corpus,
        order_trials=args.order_trials,
        replay_repeats=args.replay_repeats,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report["metrics"], indent=2, sort_keys=True))
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
