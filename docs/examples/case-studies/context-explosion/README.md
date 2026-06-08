# Context Explosion

A prompt assembly change expands a concise request into a massive repeated context.

## Failure

Operation identity remains stable because input content is not identity, while replay diagnoses context stuffing.

## Results

| Artifact | Result |
| --- | --- |
| Baseline replay | `matches_original=true`; diagnostics: `[]` |
| Candidate replay | `matches_original=true`; diagnostics: `['CONTEXT_STUFFING']` |
| Alignment | `{"matched": 2}` |
| EvidenceDiff | `{"added_operations": 0, "ambiguous_groups": 0, "diagnostics_added": 1, "diagnostics_changed": 0, "diagnostics_removed": 0, "diagnostics_unresolved": 0, "ordering_changes": 0, "removed_operations": 0, "topology_changes": 0, "total_changes": 2, "value_changes": 1}` |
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
python docs/examples/run_case_study.py context-explosion
```
