from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from demo.generate_demo import generate
from wdif.cli import app


runner = CliRunner()


def test_launch_demo_fixtures_are_runnable(tmp_path: Path):
    demo_dir = tmp_path / "demo"
    generate(demo_dir)

    baseline = demo_dir / "baseline.wdif"
    candidate = demo_dir / "candidate.wdif"

    assert runner.invoke(app, ["replay", str(baseline)]).exit_code == 0
    assert runner.invoke(app, ["replay", str(candidate)]).exit_code == 0

    alignment = runner.invoke(app, ["align", str(baseline), str(candidate), "--json"])
    evidence_diff = runner.invoke(
        app,
        ["diff", str(baseline), str(candidate), "--evidence", "--json"],
    )

    assert alignment.exit_code == 0
    assert evidence_diff.exit_code == 0
    assert json.loads(alignment.output)["summary"]["candidate_only"] == 3
    diff_summary = json.loads(evidence_diff.output)["summary"]
    assert diff_summary["added_operations"] == 3
    assert diff_summary["topology_changes"] >= 2
    assert diff_summary["diagnostics_added"] >= 1


def test_checked_in_launch_demo_matches_generator(tmp_path: Path):
    generated = tmp_path / "demo"
    generate(generated)
    checked_in = Path(__file__).resolve().parents[1] / "demo"
    generated_artifacts = {
        "baseline.wdif",
        "candidate.wdif",
        "expected_alignment.json",
        "expected_diff.json",
        "expected_output_examples.md",
        "expected_replay_baseline.json",
        "expected_replay_candidate.json",
        "README.md",
        "terminal_demo.sh",
        "narration.md",
        "traces/baseline.json",
        "traces/candidate.json",
    }

    generated_files = sorted(
        path.relative_to(generated)
        for path in generated.rglob("*")
        if path.is_file()
        and path.relative_to(generated).as_posix() in generated_artifacts
    )
    checked_in_files = sorted(
        path.relative_to(checked_in)
        for path in checked_in.rglob("*")
        if path.is_file()
        and path.relative_to(checked_in).as_posix() in generated_artifacts
    )

    assert checked_in_files == generated_files
    for relative in generated_files:
        assert (checked_in / relative).read_bytes() == (generated / relative).read_bytes()
