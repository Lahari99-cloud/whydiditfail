from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from generate_case_studies import (
    _cases,
    _ci_outcome,
    _replay_artifact,
)
from wdif import EvidenceBundle, align_evidence, diff_evidence


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def run_case(slug: str, root: Path) -> tuple[dict[str, Any], bool]:
    case = next((item for item in _cases() if item.slug == slug), None)
    if case is None:
        available = ", ".join(item.slug for item in _cases())
        raise ValueError(f"Unknown case {slug!r}. Available cases: {available}")

    case_dir = root / slug
    baseline = EvidenceBundle.from_payload(_load(case_dir / "baseline.json"))
    candidate = EvidenceBundle.from_payload(_load(case_dir / "candidate.json"))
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

    generated = {
        "baseline-replay.json": baseline_replay,
        "candidate-replay.json": candidate_replay,
        "alignment.json": alignment,
        "evidence-diff.json": evidence_diff,
        "ci-outcome.json": ci,
    }
    mismatches = [
        name
        for name, payload in generated.items()
        if _canonical(payload) != _canonical(_load(case_dir / name))
    ]
    summary = {
        "case": slug,
        "artifacts_match": not mismatches,
        "mismatched_artifacts": mismatches,
        "baseline_replay": {
            "matches_original": baseline_replay["matches_original"],
            "diagnostics": [
                item["failure_type"] for item in baseline_replay["diagnostics"]
            ],
        },
        "candidate_replay": {
            "matches_original": candidate_replay["matches_original"],
            "diagnostics": [
                item["failure_type"] for item in candidate_replay["diagnostics"]
            ],
        },
        "alignment": alignment["summary"],
        "evidence_diff": evidence_diff["summary"],
        "ci": {
            "outcome": ci["outcome"],
            "exit_code": ci["exit_code"],
            "triggers": ci["triggers"],
        },
    }
    return summary, not mismatches


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one WDIF case study.")
    parser.add_argument("case")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("docs/examples/case-studies"),
    )
    parser.add_argument(
        "--enforce-ci",
        action="store_true",
        help="Exit with the recorded CI policy outcome after artifact verification.",
    )
    args = parser.parse_args()

    summary, artifacts_match = run_case(args.case, args.root)
    print(json.dumps(summary, indent=2, sort_keys=True))
    if not artifacts_match:
        raise SystemExit(2)
    if args.enforce_ci:
        raise SystemExit(summary["ci"]["exit_code"])


if __name__ == "__main__":
    main()
