from __future__ import annotations

import json
from pathlib import Path

from benchmarks.correctness.generate_corpus import DEFAULT_SEED, generate
from benchmarks.correctness.run import run_benchmark


def test_corpus_generator_is_byte_stable(tmp_path: Path):
    first = tmp_path / "first"
    second = tmp_path / "second"

    first_manifest = generate(first, seed=DEFAULT_SEED)
    second_manifest = generate(second, seed=DEFAULT_SEED)

    assert first_manifest == second_manifest
    first_files = sorted(path.relative_to(first) for path in first.rglob("*.json"))
    second_files = sorted(path.relative_to(second) for path in second.rglob("*.json"))
    assert first_files == second_files
    for relative in first_files:
        assert (first / relative).read_bytes() == (second / relative).read_bytes()


def test_checked_in_corpus_matches_generator(tmp_path: Path):
    generated = tmp_path / "generated"
    generate(generated, seed=DEFAULT_SEED)
    root = Path(__file__).resolve().parents[1] / "benchmarks" / "corpus" / "v1"

    generated_files = sorted(path.relative_to(generated) for path in generated.rglob("*.json"))
    checked_in_files = sorted(path.relative_to(root) for path in root.rglob("*.json"))

    assert checked_in_files == generated_files
    for relative in generated_files:
        assert (root / relative).read_bytes() == (generated / relative).read_bytes()


def test_correctness_benchmark_passes_generated_corpus(tmp_path: Path):
    corpus = tmp_path / "corpus"
    manifest = generate(corpus)

    report = run_benchmark(corpus, order_trials=3, replay_repeats=2)

    assert manifest["case_count"] == 10
    assert report["passed"]
    assert report["metrics"]["alignment_precision"] == 1.0
    assert report["metrics"]["false_equivalence_rate"] == 0.0
    assert report["metrics"]["diff_determinism"] == 1.0
    assert report["metrics"]["replay_determinism"] == 1.0
    assert all(case["passed"] for case in report["cases"])


def test_checked_in_manifest_is_valid_json():
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads(
        (root / "benchmarks" / "corpus" / "v1" / "manifest.json").read_text(
            encoding="utf-8"
        )
    )

    assert manifest["schema_version"] == "wdif.benchmark-corpus.v1"
    assert manifest["case_count"] == 10
