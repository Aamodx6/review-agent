"""Relational truth repository for reviews, HITL queue, and feedback."""

from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from models.enums import HitlStatus, ReviewStatus
from models.findings import ReviewResult


class ReviewRepository(Protocol):
    async def save_review(self, result: ReviewResult) -> None: ...

    async def get_review(self, review_id: UUID) -> ReviewResult | None: ...

    async def list_reviews(self) -> list[ReviewResult]: ...

    async def list_hitl_queue(self) -> list[dict[str, Any]]: ...

    async def decide_hitl(
        self, review_id: UUID, *, status: HitlStatus, reviewer: str, comment: str = ""
    ) -> ReviewResult | None: ...

    async def list_feedback(self) -> list[dict[str, Any]]: ...


class InMemoryReviewRepository:
    """In-memory relational truth store for tests and local single-process dev."""

    def __init__(self) -> None:
        self._reviews: dict[UUID, ReviewResult] = {}
        self._hitl: dict[UUID, dict[str, Any]] = {}
        self.feedback: list[dict[str, Any]] = []

    async def save_review(self, result: ReviewResult) -> None:
        self._reviews[result.review_id] = result
        if result.status == ReviewStatus.PENDING_HITL:
            self._hitl[result.review_id] = {
                "review_id": str(result.review_id),
                "repo": result.repo,
                "pr_number": result.pr_number,
                "reason": result.hitl_reason or "Escalated",
                "status": HitlStatus.PENDING.value,
                "overall_confidence": result.overall_confidence,
                "finding_count": len(result.findings),
            }

    async def get_review(self, review_id: UUID) -> ReviewResult | None:
        return self._reviews.get(review_id)

    async def list_reviews(self) -> list[ReviewResult]:
        return list(self._reviews.values())

    async def list_hitl_queue(self) -> list[dict[str, Any]]:
        return [item for item in self._hitl.values() if item["status"] == HitlStatus.PENDING.value]

    async def decide_hitl(
        self, review_id: UUID, *, status: HitlStatus, reviewer: str, comment: str = ""
    ) -> ReviewResult | None:
        review = self._reviews.get(review_id)
        if review is None:
            return None
        if review_id in self._hitl:
            self._hitl[review_id]["status"] = status.value
            self._hitl[review_id]["reviewer"] = reviewer
            self._hitl[review_id]["decided_at"] = datetime.now(UTC).isoformat()

        new_status = (
            ReviewStatus.APPROVED
            if status == HitlStatus.APPROVED
            else ReviewStatus.REJECTED
        )
        updated = review.model_copy(update={"status": new_status})
        self._reviews[review_id] = updated
        agents = sorted({f.agent_type.value for f in review.findings}) or ["unknown"]
        created_at = datetime.now(UTC).isoformat()
        for agent in agents:
            self.feedback.append(
                {
                    "review_id": str(review_id),
                    "agent": agent,
                    "verdict": status.value,
                    "reviewer": reviewer,
                    "comment": comment,
                    "created_at": created_at,
                }
            )
        return updated

    async def list_feedback(self) -> list[dict[str, Any]]:
        return list(self.feedback)
