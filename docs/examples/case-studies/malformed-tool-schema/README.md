# Malformed Tool Schema

A deployment changes a tool argument from an object to a string and the provider rejects the call.

## Failure

The operation aligns by stable tool identity while input, status, output, and error events change.

## Results

| Artifact | Result |
| --- | --- |
| Baseline replay | `matches_original=true`; diagnostics: `[]` |
| Candidate replay | `matches_original=true`; diagnostics: `['TOOL_ERROR']` |
| Alignment | `{"matched": 2}` |
| EvidenceDiff | `{"added_operations": 0, "ambiguous_groups": 0, "diagnostics_added": 1, "diagnostics_changed": 0, "diagnostics_removed": 0, "diagnostics_unresolved": 0, "ordering_changes": 0, "removed_operations": 0, "topology_changes": 0, "total_changes": 4, "value_changes": 3}` |
| CI | `failed` with exit code `1` |

## Files

- [baseline.json](baseline.json)
- [candidate.json](candidate.json)
- [baseline-replay.json](baseline-replay.json)
- [candidate-replay.json](candidate-replay.json)
- [alignment.json](alignment.json)
- [evidence-diff.json](evidence-diff.json)
- [ci-outcome.json](ci-outcome.json)

Regenerate this case from the repository root:

```bash
python docs/examples/generate_case_studies.py
```

Verify only this case:

```bash
python docs/examples/run_case_study.py malformed-tool-schema
```
