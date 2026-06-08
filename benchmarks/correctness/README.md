# WDIF Correctness Benchmark

This benchmark measures whether WDIF preserves stable operation identity,
aligns equivalent operations without guessing, and emits deterministic
EvidenceDiff and replay results.

It is a correctness benchmark, not a throughput benchmark.

## Corpus Structure

```text
benchmarks/
  corpus/
    v1/
      manifest.json
      synthetic-linear/
        baseline.json
        candidate.json
        truth.json
      agent-plan-execute/
      tool-calling/
      rag-pipeline/
      retry-cardinality/
      fanout-fanin/
      partial-timestamps/
      missing-parent/
      randomized-identifiers/
      topology-mutation/
  correctness/
    generate_corpus.py
    run.py
    report.schema.json
```

Every case contains:

- `baseline.json`: baseline OpenInference-style evidence;
- `candidate.json`: candidate evidence with independently generated trace and
  span IDs;
- `truth.json`: labels stored outside trace attributes so benchmark metadata
  cannot affect fingerprints or alignment.

The truth contract records exact operation pairs, ambiguous groups,
cardinality-changing group matches, one-sided operations, fingerprint
equivalence groups, distinct-operation collision probes, and expected diff
summary fields.

## Scenario Coverage

| Case | Coverage |
| --- | --- |
| `synthetic-linear` | Minimal stable pipeline and basic fingerprint separation |
| `agent-plan-execute` | Planner, tool, observation, answer, and outcome drift |
| `tool-calling` | Similar sibling tool calls with distinct tool identity |
| `rag-pipeline` | Embedding, retrieval, reranking, generation, and added operation |
| `retry-cardinality` | One-to-many retry group that must not be pair-guessed |
| `fanout-fanin` | Parallel branches and link-based convergence |
| `partial-timestamps` | Partial export with a missing downstream operation and incomplete timing |
| `missing-parent` | Equivalent orphan spans with randomized absent-parent IDs |
| `randomized-identifiers` | Trace and span ID invariance |
| `topology-mutation` | Parent-child rewiring with stable operation identity |

## Generate the Corpus

```bash
python benchmarks/correctness/generate_corpus.py \
  --output benchmarks/corpus/v1 \
  --seed 20260607
```

Generation is byte-stable for a given seed. Change the corpus version when a
truth contract or scenario meaning changes.

## Run the Benchmark

```bash
python benchmarks/correctness/run.py \
  --corpus benchmarks/corpus/v1 \
  --output reports/correctness-benchmark.json \
  --order-trials 10 \
  --replay-repeats 3
```

The runner exits nonzero when a required correctness invariant fails.

## Metrics

### Alignment precision

```text
true accepted one-to-one pairs / all accepted one-to-one pairs
```

`ambiguous` and `group_matched` records are not treated as accepted pairs.

### Alignment recall

```text
true accepted one-to-one pairs / expected one-to-one pairs
```

This supplemental metric exposes excessive abstention. Precision remains the
harder requirement because WDIF should abstain before asserting false identity.

### Ambiguity rate

```text
operations in ambiguous or group-matched records / all baseline and candidate operations
```

This is informational. A nonzero rate is correct for deliberately
indistinguishable retries and duplicates.

### False equivalence rate

```text
false accepted one-to-one pairs / all accepted one-to-one pairs
```

The report also includes a fingerprint false-equivalence rate over labeled
distinct-operation probes.

### Diff determinism

```text
byte-identical canonical diffs / randomized input-order trials
```

Each trial shuffles baseline and candidate spans independently.

### Replay determinism

```text
valid, diagnostic-stable replays / replay attempts
```

Both sides of every case are captured and replayed repeatedly.

## Pass Criteria

The benchmark passes only when:

- alignment precision is `1.0`;
- false equivalence rates are `0.0`;
- fingerprint invariance is `1.0`;
- diff determinism is `1.0`;
- replay determinism is `1.0`;
- every case matches its expected alignment and diff labels.

Ambiguity rate is deliberately not required to be zero.

## Report Format

Reports use `wdif.benchmark-report.v1`. The machine-readable contract is
[report.schema.json](report.schema.json).

Top-level fields:

```json
{
  "schema_version": "wdif.benchmark-report.v1",
  "runner_version": "wdif.correctness-benchmark.v1",
  "corpus": {
    "schema_version": "wdif.benchmark-corpus.v1",
    "seed": 20260607,
    "case_count": 10,
    "sha256": "..."
  },
  "passed": true,
  "metrics": {
    "alignment_precision": 1.0,
    "ambiguity_rate": 0.101449,
    "false_equivalence_rate": 0.0,
    "diff_determinism": 1.0,
    "replay_determinism": 1.0
  },
  "totals": {},
  "cases": []
}
```

Per-case records include classifications, expected-vs-actual diff failures,
unstable shuffle seeds, timings, counts, and human-readable failure messages.

## Adding Cases

1. Add an immutable scenario definition to `_cases()` in
   `generate_corpus.py`.
2. Label pairable operations and ambiguity explicitly.
3. Add at least one distinct fingerprint probe when the case contains
   look-alike operations.
4. Regenerate `benchmarks/corpus/v1`.
5. Run the correctness benchmark and the full test suite.

Do not place logical IDs or expected labels inside trace attributes. That would
allow benchmark metadata to leak into operation identity.
