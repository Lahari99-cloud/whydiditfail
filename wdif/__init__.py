"""WhyDidItFail: deterministic local diagnostics for AI trace failures."""

from wdif.engine import DiagnosticEngine
from wdif.evidence import EvidenceBundle, SpanEvidence
from wdif.alignment import AlignmentResult, align_evidence, generate_candidates
from wdif.evidence_diff import EvidenceDiff, diff_evidence
from wdif.models import FailureDiagnostic, FailureType, SpanType, TraceSpan
from wdif.parser import OpenInferenceParser

__all__ = [
    "DiagnosticEngine",
    "AlignmentResult",
    "EvidenceBundle",
    "EvidenceDiff",
    "FailureDiagnostic",
    "FailureType",
    "OpenInferenceParser",
    "SpanType",
    "SpanEvidence",
    "align_evidence",
    "diff_evidence",
    "generate_candidates",
    "TraceSpan",
]
