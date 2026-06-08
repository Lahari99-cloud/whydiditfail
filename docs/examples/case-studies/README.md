# Runnable WDIF Case Studies

These fixtures demonstrate deterministic replay, ID-independent alignment,
structural EvidenceDiff, and repository-owned CI decisions on realistic AI
system failures.

| Case | Baseline spans | Candidate spans | CI |
| --- | ---: | ---: | --- |
| [RAG Retrieval Regression](rag-retrieval-regression/README.md) | 3 | 3 | `failed` |
| [Tool Retry Storm](tool-retry-storm/README.md) | 2 | 5 | `failed` |
| [Broken MCP Workflow](broken-mcp-workflow/README.md) | 4 | 4 | `failed` |
| [Agent Loop](agent-loop/README.md) | 3 | 6 | `failed` |
| [Context Explosion](context-explosion/README.md) | 2 | 2 | `failed` |
| [Missing Tool Response](missing-tool-response/README.md) | 3 | 2 | `failed` |
| [Hallucination Cascade](hallucination-cascade/README.md) | 3 | 4 | `failed` |
| [Malformed Tool Schema](malformed-tool-schema/README.md) | 2 | 2 | `failed` |
| [Retrieval Drift](retrieval-drift/README.md) | 3 | 3 | `failed` |
| [Service Dependency Failure](service-dependency-failure/README.md) | 3 | 3 | `failed` |

Each directory contains:

- `baseline.json` and `candidate.json`;
- normalized baseline and candidate replay results;
- canonical `alignment.json`;
- canonical `evidence-diff.json`;
- `ci-outcome.json`;
- a case-specific README.

Regenerate every artifact:

```bash
python docs/examples/generate_case_studies.py
```

Run and verify one fixture:

```bash
python docs/examples/run_case_study.py rag-retrieval-regression
```

Pass `--enforce-ci` when the command should exit with the case's recorded CI
exit code. All included examples intentionally represent regressions, so their
policy outcomes are `failed`.
