"""Deterministic aggregator and confidence-weighted HITL gate (L2, L7, L8)."""

from models.enums import ReviewStatus, Severity
from models.findings import Finding


def deduplicate_findings(findings: list[Finding]) -> list[Finding]:
    """Keep highest-confidence finding per (file_path, line_start, line_end)."""
    by_loc: dict[tuple[str, int, int], Finding] = {}
    for finding in findings:
        key = (finding.file_path, finding.line_start, finding.line_end)
        existing = by_loc.get(key)
        if existing is None or finding.confidence > existing.confidence:
            by_loc[key] = finding
    return list(by_loc.values())


def evaluate_hitl_gate(
    findings: list[Finding],
    *,
    confidence_threshold: float = 0.75,
    failed_specialists: list[str] | None = None,
) -> tuple[ReviewStatus, float, str | None]:
    """Compute overall confidence and decide auto-post vs. HITL escalation."""
    if failed_specialists:
        overall_confidence = (
            0.0 if not findings else sum(f.confidence for f in findings) / len(findings)
        )
        reason = f"Incomplete review: specialist(s) failed ({', '.join(failed_specialists)})"
        if any(f.severity == Severity.CRITICAL for f in findings):
            reason += "; critical finding requires human review"
        return ReviewStatus.PENDING_HITL, overall_confidence, reason

    if not findings:
        return ReviewStatus.POSTED, 1.0, None

    overall_confidence = sum(f.confidence for f in findings) / len(findings)
    if any(f.severity == Severity.CRITICAL for f in findings):
        return ReviewStatus.PENDING_HITL, overall_confidence, "Critical finding requires human review"
    if overall_confidence < confidence_threshold:
        return (
            ReviewStatus.PENDING_HITL,
            overall_confidence,
            f"Overall confidence {overall_confidence:.2f} below {confidence_threshold:.2f}",
        )
    return ReviewStatus.POSTED, overall_confidence, None
