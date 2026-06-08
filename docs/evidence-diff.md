# EvidenceDiff v1

`wdif.evidence-diff.v1` compares two `EvidenceBundle` instances through
`wdif.semantic-alignment.v1`.

The diff reports:

- added and removed operations,
- ambiguity and group matches without guessing occurrence identity,
- parent/child and span-link topology changes,
- conservative interval ordering changes,
- resource/service and instrumentation-scope changes,
- attribute, event, and status changes,
- existing diagnostic changes remapped through uniquely aligned operations.

Ordering is one of `before`, `after`, `concurrent`, or `unknown`. WDIF only
compares intervals inside the same preserved resource clock domain and only
when all nanosecond boundaries are present and valid. Ordering is descriptive;
it never creates a causal relationship.

Diagnostics attached to ambiguous or unaligned operations remain explicitly
unresolved. Diff output uses canonical compact JSON and carries stable schema,
alignment, regression, and ordering algorithm versions for CI consumers.
