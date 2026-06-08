from __future__ import annotations

import json
from pathlib import Path

from docs.examples.generate_case_studies import DEFAULT_SEED, generate


def test_case_studies_generate_all_required_artifacts(tmp_path: Path):
    output = tmp_path / "case-studies"

    manifest = generate(output, seed=DEFAULT_SEED)

    assert manifest["case_count"] == 10
    required = {
        "baseline.json",
        "candidate.json",
        "baseline-replay.json",
        "candidate-replay.json",
        "alignment.json",
        "evidence-diff.json",
        "ci-outcome.json",
        "README.md",
    }
    for case in manifest["cases"]:
        case_dir = output / case["path"]
        assert required == {path.name for path in case_dir.iterdir()}
        assert json.loads((case_dir / "baseline-replay.json").read_text())[
            "matches_original"
        ]
        assert json.loads((case_dir / "candidate-replay.json").read_text())[
            "matches_original"
        ]
    assert (output / "README.md").exists()


def test_checked_in_case_studies_match_generator(tmp_path: Path):
    generated = tmp_path / "generated"
    generate(generated, seed=DEFAULT_SEED)
    checked_in = (
        Path(__file__).resolve().parents[1]
        / "docs"
        / "examples"
        / "case-studies"
    )

    generated_files = sorted(
        path.relative_to(generated) for path in generated.rglob("*") if path.is_file()
    )
    checked_in_files = sorted(
        path.relative_to(checked_in) for path in checked_in.rglob("*") if path.is_file()
    )
    assert checked_in_files == generated_files
    for relative in generated_files:
        assert (checked_in / relative).read_bytes() == (generated / relative).read_bytes()
