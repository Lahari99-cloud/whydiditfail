# Benchmark Methodology

WDIF benchmarks must be reproducible and must distinguish throughput from
correctness.

## Current Synthetic Benchmark

The included generator creates one root span and a configurable number of LLM,
retriever, and tool children:

```bash
python benchmarks/synthesize.py \
  --spans 100000 \
  --output benchmarks/synthetic_100k.json

python benchmarks/run_benchmark.py \
  --trace benchmarks/synthetic_100k.json
```

The runner reports parsing time, analysis time, total spans, diagnostics,
spans/second, and analyzed prompt tokens/second.

## Reporting Requirements

Every published result should include:

- WDIF commit and version;
- operating system and CPU;
- available memory;
- Python and dependency versions;
- process count and concurrency;
- input format and span topology;
- warm-up count;
- measured iteration count;
- median, p95, and maximum duration;
- peak resident memory when available.

## Benchmark Classes

### Ingestion throughput

Measure OTLP JSON, OTLP protobuf, OpenInference JSON, JSONL, and split-trace
staging independently.

### Canonical evidence

Measure EvidenceBundle construction, canonical serialization, evidence hashing,
and protobuf wire preservation.

### Semantic alignment

Measure sparse candidate count, accepted matches, ambiguity rate, and runtime
for unique, duplicate-heavy, fan-out, and partial-trace fixtures.

### EvidenceDiff

Measure operation count, topology edge count, ordering-pair count, canonical
output size, and runtime.

### Correctness corpus

Throughput is not useful without alignment quality. Maintain labeled fixtures
and report accepted-match precision, recall, ambiguity rate, and abstention
rate. WDIF should prefer lower recall over false equivalence.

The checked-in v1 corpus covers synthetic, agent, tool-calling, RAG, retry,
fan-out/fan-in, partial, missing-parent, randomized-ID, and topology-mutation
traces.

```bash
python benchmarks/correctness/generate_corpus.py \
  --output benchmarks/corpus/v1

python benchmarks/correctness/run.py \
  --corpus benchmarks/corpus/v1 \
  --output reports/correctness-benchmark.json
```

See the [correctness benchmark contract](../benchmarks/correctness/README.md)
for metric definitions, pass criteria, corpus versioning, and the report
schema.

## Interpretation

Synthetic throughput does not establish:

- production representativeness;
- distributed clock comparability;
- causal correctness;
- diagnostic accuracy;
- memory behavior at collector-scale cardinality.

Do not publish a single "logs per second" number without the workload and
machine details required to reproduce it.
