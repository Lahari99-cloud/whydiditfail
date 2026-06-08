# Tool Retry Storm

A payment lookup changes from one successful call to four indistinguishable attempts.

## Failure

WDIF preserves the one-to-many retry group instead of inventing pairwise identities.

## Results

| Artifact | Result |
| --- | --- |
| Baseline replay | `matches_original=true`; diagnostics: `[]` |
| Candidate replay | `matches_original=true`; diagnostics: `['AGENT_LOOP', 'TOOL_ERROR', 'TOOL_ERROR', 'TOOL_ERROR', 'TOOL_ERROR']` |
| Alignment | `{"group_matched": 1, "matched": 1}` |
| EvidenceDiff | `{"added_operations": 0, "ambiguous_groups": 1, "diagnostics_added": 0, "diagnostics_changed": 0, "diagnostics_removed": 0, "diagnostics_unresolved": 5, "ordering_changes": 0, "removed_operations": 0, "topology_changes": 0, "total_changes": 5, "value_changes": 0}` |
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
python docs/examples/run_case_study.py tool-retry-storm
```
