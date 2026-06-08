"""Example repository-owned CI policy for WDIF structural evidence diffs."""

from __future__ import annotations

import json
from pathlib import Path

from wdif import EvidenceBundle, diff_evidence


def load(path: str) -> EvidenceBundle:
    return EvidenceBundle.from_payload(
        json.loads(Path(path).read_text(encoding="utf-8"))
    )


def main() -> int:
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
    return 1 if blocked else 0


if __name__ == "__main__":
    raise SystemExit(main())
