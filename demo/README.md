# WDIF 90-Second Launch Demo

This demo shows deterministic replay, semantic alignment, and structural
EvidenceDiff on a realistic RAG agent regression.

## Files

```text
demo/
|-- baseline.wdif
|-- candidate.wdif
|-- expected_alignment.json
|-- expected_diff.json
|-- README.md
|-- terminal_demo.sh
|-- narration.md
`-- traces/
    |-- baseline.json
    `-- candidate.json
```

The baseline trace has retrieval returning five documents, a successful order
tool call, and a grounded answer. The candidate trace has empty retrieval,
a retry chain, changed topology, failed tool evidence, and an unsupported
downstream answer.

## Exact Commands

```bash
wdif replay baseline.wdif
wdif replay candidate.wdif
wdif align baseline.wdif candidate.wdif
wdif diff baseline.wdif candidate.wdif --evidence
```

Machine-readable artifacts:

- `expected_alignment.json`
- `expected_diff.json`
- `expected_replay_baseline.json`
- `expected_replay_candidate.json`

## Record With Asciinema

From the repository root:

```bash
asciinema rec demo.cast -c "bash demo/terminal_demo.sh"
```

If `wdif` is not installed on PATH:

```bash
WDIF_CMD="python -m wdif.cli" asciinema rec demo.cast -c "bash demo/terminal_demo.sh"
```

## Regenerate Fixtures

```bash
python demo/generate_demo.py
```

Expected output excerpts are in `expected_output_examples.md`.
