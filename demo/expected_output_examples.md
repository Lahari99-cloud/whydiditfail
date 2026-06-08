# Expected CLI Output Examples

## `wdif replay baseline.wdif`

```text
Snapshot ID: launch-demo:baseline
Hash valid: True
Manifest valid: True
Replay status: MATCH
Diff count: 0
```

## `wdif replay candidate.wdif`

```text
Snapshot ID: launch-demo:candidate
Hash valid: True
Manifest valid: True
Replay status: MATCH
Diff count: 0
Diagnostics: RETRIEVER_MISS, TOOL_ERROR, TOOL_ERROR, TOOL_ERROR, TOOL_ERROR, UNGROUNDED_ANSWER
```

## `wdif align baseline.wdif candidate.wdif`

```text
candidate_only: 3
matched: 4
```

## `wdif diff baseline.wdif candidate.wdif --evidence`

```text
added_operations: 3
topology_changes: 4
value_changes: 3
diagnostics_added: 3
total_changes: 16
```
