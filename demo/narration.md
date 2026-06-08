# 90-Second Launch Demo Narration

0:00 - 0:10
This is WhyDidItFail: deterministic replay and structural regression analysis
for AI traces. We start with a known-good RAG agent snapshot.

0:10 - 0:25
`wdif replay baseline.wdif` verifies that the original evidence still produces
the same diagnostics. The baseline is clean: retrieval returns five documents,
the order lookup succeeds, and the final answer is grounded.

0:25 - 0:40
Now replay the candidate. The snapshot is still deterministic, so we can trust
the comparison. But the candidate now has retrieval miss, tool failures, and an
unsupported downstream answer.

0:40 - 1:00
`wdif align baseline.wdif candidate.wdif` matches equivalent operations even
though trace IDs and span IDs changed. The RAG root, retriever, final tool call,
and answer are aligned semantically. The retry chain is new candidate-only
structure.

1:00 - 1:20
`wdif diff baseline.wdif candidate.wdif --evidence` shows the regression
artifact: added retry operations, parent-child topology changes, value changes,
new diagnostics, and deterministic machine-readable output for CI.

1:20 - 1:30
The point is simple: replay proves the evidence is stable, alignment tells us
which operations are comparable, and EvidenceDiff shows exactly what changed in
the execution structure.
