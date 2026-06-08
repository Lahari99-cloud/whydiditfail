# Architecture

WDIF is a local evidence-processing pipeline. It does not collect telemetry
from applications and does not provide a hosted backend.

![WDIF evidence regression architecture](assets/evidence-regression.svg)

## Processing Layers

### Evidence ingestion

`EvidenceBundle v2` ingests OTLP JSON, OTLP protobuf, and OpenInference-style
JSON. It preserves:

- resource and service attributes;
- instrumentation scope;
- typed attributes;
- span events and links;
- status, trace state, and flags;
- dropped-item counts;
- nanosecond timestamps;
- unknown source fields.

Raw evidence and derived semantics remain separate. Missing evidence is not
inferred.

### Canonical evidence

Canonical compact JSON provides byte-stable serialization. SHA-256 evidence
hashes are computed over that canonical representation. OTLP protobuf ingestion
also preserves the original wire payload and digest.

### Operation identity

Versioned operation fingerprints describe semantic identity while excluding
execution-specific and outcome-specific fields:

- trace and span IDs;
- parent IDs;
- timestamps and duration;
- status and errors;
- outputs and token counts;
- service instance IDs.

### Semantic alignment

Alignment combines operation fingerprints, service identity, operation type,
span kind, normalized names, stable attributes, and parent/child/link
neighborhoods.

Unique defensible matches become `matched`. Indistinguishable duplicates become
`ambiguous`. Equivalent groups with changed cardinality become `group_matched`.

### EvidenceDiff

`EvidenceDiff v1` reports:

- added and removed operations;
- parent/child and link topology changes;
- interval ordering changes;
- service and instrumentation changes;
- attribute, event, and status changes;
- diagnostics remapped through unique aligned operations.

Ordering is descriptive, not causal. Cross-domain or incomplete timing evidence
produces `unknown`.

## Compatibility Boundary

The v0.1 `TraceSpan` and `.wdif` snapshot path remains available. The v2
evidence layer has a backward adapter that records unavailable v1 evidence as
legacy loss rather than fabricating resource, scope, event, link, trace-state,
or nanosecond data.

## Trust Boundary

WDIF can prove:

- bytes were preserved according to a versioned evidence contract;
- canonical serialization and hashes are stable;
- replay reproduced the same diagnostic result;
- semantic alignment followed a versioned deterministic algorithm;
- structural diff output is reproducible.

WDIF cannot prove that upstream instrumentation was complete or truthful.
