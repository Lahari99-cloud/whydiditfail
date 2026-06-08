import json
from pathlib import Path

from typer.testing import CliRunner

from wdif.cli import app
from wdif.evidence import EvidenceBundle
from wdif.replay import EvidenceSnapshotEngine, ReplayEngine, diff_snapshots
from wdif.replay.engine import validate_determinism_manifest


runner = CliRunner()


def test_snapshot_replay_preserves_diagnostics(tmp_path: Path):
    trace_file = tmp_path / "trace.json"
    snapshot_file = tmp_path / "trace.wdif"
    trace_file.write_text(
        json.dumps(
            {
                "spans": [
                    {
                        "id": "retriever",
                        "trace_id": "replay-1",
                        "name": "search",
                        "attributes": {"openinference.span.kind": "RETRIEVER"},
                        "output": {"documents": []},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    snapshot = EvidenceSnapshotEngine().capture_trace_file(trace_file)
    EvidenceSnapshotEngine.save_snapshot(snapshot, snapshot_file)
    loaded = EvidenceSnapshotEngine.load_snapshot(snapshot_file)
    result = ReplayEngine().replay(loaded)

    assert loaded.validate_hash()
    assert validate_determinism_manifest(loaded)["valid"]
    assert result.matches_original
    assert result.determinism_manifest_valid
    assert result.diagnostic_diff["changed_count"] == 0
    assert result.original_diagnostics == result.replay_diagnostics


def test_snapshot_hash_detects_tampering(tmp_path: Path):
    trace_file = tmp_path / "trace.json"
    snapshot_file = tmp_path / "trace.wdif"
    trace_file.write_text(
        json.dumps(
            {
                "spans": [
                    {
                        "id": "retriever",
                        "trace_id": "replay-2",
                        "name": "search",
                        "attributes": {"openinference.span.kind": "RETRIEVER"},
                        "output": {"documents": []},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    snapshot = EvidenceSnapshotEngine().capture_trace_file(trace_file)
    EvidenceSnapshotEngine.save_snapshot(snapshot, snapshot_file)

    data = json.loads(snapshot_file.read_text(encoding="utf-8"))
    data["roots"][0]["name"] = "tampered"
    snapshot_file.write_text(json.dumps(data), encoding="utf-8")

    loaded = EvidenceSnapshotEngine.load_snapshot(snapshot_file)
    result = ReplayEngine().replay(loaded)

    assert not loaded.validate_hash()
    assert not result.matches_original
    assert not result.snapshot_hash_valid
    assert not result.determinism_manifest_valid


def test_determinism_manifest_detects_diagnostic_drift(tmp_path: Path):
    trace_file = tmp_path / "trace.json"
    snapshot_file = tmp_path / "trace.wdif"
    trace_file.write_text(
        json.dumps(
            {
                "spans": [
                    {
                        "id": "retriever",
                        "trace_id": "replay-3",
                        "name": "search",
                        "attributes": {"openinference.span.kind": "RETRIEVER"},
                        "output": {"documents": []},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    snapshot = EvidenceSnapshotEngine().capture_trace_file(trace_file)
    EvidenceSnapshotEngine.save_snapshot(snapshot, snapshot_file)

    data = json.loads(snapshot_file.read_text(encoding="utf-8"))
    data["diagnostics"][0]["confidence_score"] = 0.123
    snapshot_file.write_text(json.dumps(data), encoding="utf-8")

    loaded = EvidenceSnapshotEngine.load_snapshot(snapshot_file)
    validation = validate_determinism_manifest(loaded)

    assert not validation["valid"]
    assert "diagnostics_hash" in validation["mismatches"]


def test_snapshot_diff_reports_new_failure(tmp_path: Path):
    before_trace = tmp_path / "before.json"
    after_trace = tmp_path / "after.json"
    before_trace.write_text(
        json.dumps({"spans": [{"id": "root", "name": "root", "attributes": {"openinference.span.kind": "CHAIN"}}]}),
        encoding="utf-8",
    )
    after_trace.write_text(
        json.dumps(
            {
                "spans": [
                    {
                        "id": "retriever",
                        "name": "search",
                        "attributes": {"openinference.span.kind": "RETRIEVER"},
                        "output": {"documents": []},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    before = EvidenceSnapshotEngine().capture_trace_file(before_trace)
    after = EvidenceSnapshotEngine().capture_trace_file(after_trace)
    diff = diff_snapshots(before, after)

    assert diff["diagnostic_diff"]["added"] == ["|retriever|RETRIEVER_MISS"]
    assert diff["diagnostic_diff"]["changed_count"] == 1
    assert diff["snapshot_a_manifest_valid"]
    assert diff["snapshot_b_manifest_valid"]


def test_snapshot_replay_cli_roundtrip(tmp_path: Path):
    trace_file = tmp_path / "trace.json"
    snapshot_file = tmp_path / "trace.wdif"
    trace_file.write_text(
        json.dumps(
            {
                "spans": [
                    {
                        "id": "retriever",
                        "trace_id": "replay-cli",
                        "name": "search",
                        "attributes": {"openinference.span.kind": "RETRIEVER"},
                        "output": {"documents": []},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    snapshot_result = runner.invoke(
        app,
        ["snapshot", str(trace_file), "--output", str(snapshot_file), "--json"],
    )
    replay_result = runner.invoke(app, ["replay", str(snapshot_file), "--json"])

    assert snapshot_result.exit_code == 0
    assert replay_result.exit_code == 0
    assert '"matches_original": true' in replay_result.output
    assert '"determinism_manifest_valid": true' in replay_result.output


def test_snapshot_embeds_evidence_bundle_v2(tmp_path: Path):
    trace_file = tmp_path / "trace.json"
    trace_file.write_text(
        json.dumps(
            {
                "spans": [
                    {
                        "id": "root",
                        "trace_id": "embedded-v2",
                        "name": "root",
                        "resource": {
                            "attributes": {
                                "service.name": "demo-service",
                            }
                        },
                        "attributes": {
                            "openinference.span.kind": "CHAIN",
                            "gen_ai.operation.name": "chain",
                        },
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    snapshot = EvidenceSnapshotEngine().capture_trace_file(trace_file)
    embedded = snapshot.metadata["evidence_bundle_v2"]
    restored = EvidenceBundle.from_canonical_dict(embedded)

    assert restored.schema_version == "wdif.evidence.v2"
    assert restored.resources[0].service_identity.name == "demo-service"


def test_cli_align_and_structural_diff_snapshots(tmp_path: Path):
    baseline_trace = tmp_path / "baseline.json"
    candidate_trace = tmp_path / "candidate.json"
    baseline_snapshot = tmp_path / "baseline.wdif"
    candidate_snapshot = tmp_path / "candidate.wdif"
    baseline_trace.write_text(
        json.dumps(
            {
                "spans": [
                    {
                        "id": "root-a",
                        "trace_id": "trace-a",
                        "name": "root",
                        "attributes": {
                            "openinference.span.kind": "CHAIN",
                            "gen_ai.operation.name": "chain",
                        },
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    candidate_trace.write_text(
        json.dumps(
            {
                "spans": [
                    {
                        "id": "root-b",
                        "trace_id": "trace-b",
                        "name": "root",
                        "attributes": {
                            "openinference.span.kind": "CHAIN",
                            "gen_ai.operation.name": "chain",
                        },
                    },
                    {
                        "id": "tool-b",
                        "trace_id": "trace-b",
                        "parent_id": "root-b",
                        "name": "tool",
                        "attributes": {
                            "openinference.span.kind": "TOOL",
                            "gen_ai.operation.name": "execute_tool",
                            "gen_ai.tool.name": "search",
                        },
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    EvidenceSnapshotEngine.save_snapshot(
        EvidenceSnapshotEngine().capture_trace_file(baseline_trace),
        baseline_snapshot,
    )
    EvidenceSnapshotEngine.save_snapshot(
        EvidenceSnapshotEngine().capture_trace_file(candidate_trace),
        candidate_snapshot,
    )

    alignment = runner.invoke(
        app,
        ["align", str(baseline_snapshot), str(candidate_snapshot), "--json"],
    )
    evidence_diff = runner.invoke(
        app,
        ["diff", str(baseline_snapshot), str(candidate_snapshot), "--evidence", "--json"],
    )

    assert alignment.exit_code == 0
    assert '"matched": 1' in alignment.output
    assert '"candidate_only": 1' in alignment.output
    assert evidence_diff.exit_code == 0
    assert '"added_operations": 1' in evidence_diff.output
    assert '"schema_version": "wdif.evidence-diff.v1"' in evidence_diff.output


def test_cli_diff_preserves_v1_default_contract(tmp_path: Path):
    trace_file = tmp_path / "trace.json"
    snapshot_file = tmp_path / "trace.wdif"
    trace_file.write_text(
        json.dumps(
            {
                "spans": [
                    {
                        "id": "root",
                        "trace_id": "compatibility",
                        "name": "root",
                        "attributes": {"openinference.span.kind": "CHAIN"},
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    EvidenceSnapshotEngine.save_snapshot(
        EvidenceSnapshotEngine().capture_trace_file(trace_file),
        snapshot_file,
    )

    result = runner.invoke(
        app,
        ["diff", str(snapshot_file), str(snapshot_file), "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert "trace_id_matches" in payload
    assert "diagnostic_diff" in payload
    assert "schema_version" not in payload
