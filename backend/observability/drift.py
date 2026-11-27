"""Drift detection over HITL feedback and agent rejection rates (Phase 20)."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class DriftAlert:
    agent: str
    rejection_rate: float
    sample_count: int


def detect_drift(
    feedback_rows: list[dict[str, Any]],
    *,
    max_rejection_rate: float = 0.3,
    min_samples: int = 5,
) -> list[DriftAlert]:
    """Flag agents whose rejection/dispute rate exceeds threshold with enough evidence."""
    counts: dict[str, list[bool]] = {}
    for row in feedback_rows:
        agent = str(row.get("agent", "unknown"))
        verdict = str(row.get("verdict", ""))
        counts.setdefault(agent, []).append(verdict in {"rejected", "disputed"})

    alerts: list[DriftAlert] = []
    for agent, outcomes in counts.items():
        if len(outcomes) < min_samples:
            continue
        rate = sum(1 for bad in outcomes if bad) / len(outcomes)
        if rate > max_rejection_rate:
            alerts.append(DriftAlert(agent=agent, rejection_rate=round(rate, 3), sample_count=len(outcomes)))
    return alerts
