# Semantic Alignment

`wdif.semantic-alignment.v1` compares two `EvidenceBundle` instances without
using trace IDs, span IDs, timestamps, duration, status, errors, output values,
token counts, or diagnostics as operation identity.

Candidate generation uses versioned operation fingerprints, logical service
identity, operation type, span kind, normalized name, stable semantic
attributes, and parent/child/link fingerprint neighborhoods.

Exact unique fingerprint and neighborhood matches are accepted first.
Remaining candidates require a deterministic mutual-best score with a minimum
margin. Equal indistinguishable duplicates are emitted as `ambiguous`; source
order and timestamps are never used to guess occurrence identity. Equivalent
sets with changed cardinality are `group_matched`.

Output classifications are:

- `matched`
- `baseline_only`
- `candidate_only`
- `ambiguous`
- `group_matched`

Alignment JSON is canonical and byte-stable for equivalent bundles regardless
of input span ordering.
