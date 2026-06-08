# WDIF Example Outputs

These examples are small, illustrative artifacts for documentation and code
review. They show the shape of canonical machine-readable outputs without
pretending to be a complete production trace.

- [alignment-output.json](alignment-output.json) shows deterministic semantic
  alignment classifications.
- [evidence-diff-output.json](evidence-diff-output.json) shows a compact
  structural regression report.
- [compare_ai_evidence.py](compare_ai_evidence.py) is an example
  repository-owned CI acceptance policy.
- [Runnable case studies](case-studies/README.md) provide ten complete
  baseline/candidate, replay, alignment, EvidenceDiff, and CI workflows.
- [generate_case_studies.py](generate_case_studies.py) regenerates every case.
- [run_case_study.py](run_case_study.py) verifies one checked-in case.

Generated outputs in a real repository should be produced from
`canonical_bytes()` so review diffs are stable across platforms and input
ordering.
