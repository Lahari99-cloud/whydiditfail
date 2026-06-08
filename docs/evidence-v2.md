# Evidence Bundle v2

`wdif.evidence.v2` is the lossless normalized evidence contract for WDIF v0.2.
It is intentionally separate from the legacy `TraceSpan` model used by the
v0.1 diagnostic and replay engine.

The bundle preserves OTLP resources, instrumentation scopes, typed attributes,
span events, links, status, trace state, flags, dropped-item counts,
nanosecond timestamps, service identity, source positions, and unknown JSON
fields. OTLP protobuf ingestion additionally retains the original wire bytes
and their SHA-256 digest so fields unknown to the installed descriptor remain
recoverable.

Missing nanosecond timestamps remain absent. Legacy millisecond timestamps are
stored under `legacy_time` and are not promoted to nanosecond precision.

Canonical JSON uses sorted object keys and compact UTF-8 encoding. Evidence
hashes are SHA-256 digests of the canonical bundle. Top-level resources,
scopes, and spans are sorted by stable source identifiers while event, link,
and attribute source order is preserved explicitly.

Operation fingerprints use the versioned
`wdif.operation-fingerprint.v1` contract. They exclude trace IDs, span IDs,
parent IDs, timestamps, durations, status, outputs, service instance IDs, and
service versions. Duplicate equivalent operations share a fingerprint and are
marked explicitly as ambiguous; no occurrence identity is synthesized.

The v1 adapter preserves legacy topology, attributes, input/output payloads,
and millisecond timestamps. Evidence absent from v1 is recorded as legacy loss
rather than inferred.
