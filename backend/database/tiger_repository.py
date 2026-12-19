"""Asyncpg relational repository for pr_review_records, finding_records, and HITL (ADR-003)."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import asyncpg

from models.enums import AgentType, HitlStatus, ReviewStatus, Severity
from models.findings import Finding, ReviewResult


class TigerReviewRepository:
    """Persists review truth, findings, HITL queue, and feedback in Tiger Cloud / Postgres."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def save_review(self, result: ReviewResult, *, delivery_id: str | None = None) -> None:
        async with self._pool.acquire() as conn, conn.transaction():
            await conn.execute(
                """
                INSERT INTO pr_review_records (
                    id, delivery_id, repo, pr_number, head_sha, status, overall_confidence, github_review_id
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                ON CONFLICT (id) DO UPDATE
                    SET status = EXCLUDED.status,
                        overall_confidence = EXCLUDED.overall_confidence,
                        github_review_id = EXCLUDED.github_review_id,
                        updated_at = now()
                """,
                result.review_id,
                delivery_id or str(result.review_id),
                result.repo,
                result.pr_number,
                result.head_sha,
                result.status.value,
                result.overall_confidence,
                result.github_review_id,
            )
            await conn.execute("DELETE FROM finding_records WHERE review_id = $1", result.review_id)
            if result.findings:
                await conn.executemany(
                    """
                    INSERT INTO finding_records (
                        id, review_id, agent_type, severity, category, summary,
                        file_path, line_start, line_end, suggestion, confidence, rationale
                    ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
                    """,
                    [
                        (
                            f.id,
                            result.review_id,
                            f.agent_type.value,
                            f.severity.value,
                            f.category,
                            f.summary,
                            f.file_path,
                            f.line_start,
                            f.line_end,
                            f.suggestion,
                            f.confidence,
                            f.rationale,
                        )
                        for f in result.findings
                    ],
                )
            if result.status == ReviewStatus.PENDING_HITL:
                await conn.execute(
                    """
                    INSERT INTO hitl_reviews (review_id, reason, status)
                    VALUES ($1, $2, 'pending')
                    ON CONFLICT (review_id) DO NOTHING
                    """,
                    result.review_id,
                    result.hitl_reason or "Escalated",
                )

    async def get_review(self, review_id: UUID) -> ReviewResult | None:
        async with self._pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM pr_review_records WHERE id = $1", review_id)
            if row is None:
                return None
            f_rows = await conn.fetch("SELECT * FROM finding_records WHERE review_id = $1", review_id)
        return self._to_result(row, f_rows)

    async def list_reviews(self) -> list[ReviewResult]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch("SELECT * FROM pr_review_records ORDER BY created_at DESC LIMIT 100")
            results: list[ReviewResult] = []
            for row in rows:
                f_rows = await conn.fetch("SELECT * FROM finding_records WHERE review_id = $1", row["id"])
                results.append(self._to_result(row, f_rows))
        return results

    async def list_hitl_queue(self) -> list[dict[str, Any]]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT h.review_id, r.repo, r.pr_number, h.reason, h.status, r.overall_confidence
                FROM hitl_reviews h
                JOIN pr_review_records r ON r.id = h.review_id
                WHERE h.status = 'pending'
                ORDER BY h.created_at ASC
                """
            )
        return [
            {
                "review_id": str(r["review_id"]),
                "repo": r["repo"],
                "pr_number": r["pr_number"],
                "reason": r["reason"],
                "status": r["status"],
                "overall_confidence": float(r["overall_confidence"]),
            }
            for r in rows
        ]

    async def decide_hitl(
        self, review_id: UUID, *, status: HitlStatus, reviewer: str, comment: str = ""
    ) -> ReviewResult | None:
        new_status = ReviewStatus.APPROVED if status == HitlStatus.APPROVED else ReviewStatus.REJECTED
        async with self._pool.acquire() as conn, conn.transaction():
            await conn.execute(
                """
                UPDATE hitl_reviews SET status = $2, reviewer = $3, decided_at = $4
                WHERE review_id = $1
                """,
                review_id,
                status.value,
                reviewer,
                datetime.now(UTC),
            )
            await conn.execute(
                "UPDATE pr_review_records SET status = $2, updated_at = now() WHERE id = $1",
                review_id,
                new_status.value,
            )
            await conn.execute(
                """
                INSERT INTO hitl_feedback (review_id, verdict, comment, author)
                VALUES ($1, $2, $3, $4)
                """,
                review_id,
                status.value,
                comment,
                reviewer,
            )
        return await self.get_review(review_id)

    async def list_feedback(self) -> list[dict[str, Any]]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT
                    hf.review_id,
                    COALESCE(fr_finding.agent_type, fr_review.agent_type, 'unknown') AS agent,
                    hf.verdict,
                    hf.author AS reviewer,
                    hf.comment,
                    hf.created_at
                FROM hitl_feedback hf
                LEFT JOIN finding_records fr_finding ON fr_finding.id = hf.finding_id
                LEFT JOIN LATERAL (
                    SELECT DISTINCT agent_type
                    FROM finding_records
                    WHERE review_id = hf.review_id
                ) fr_review ON hf.finding_id IS NULL
                ORDER BY hf.created_at DESC
                """
            )
        return [
            {
                "review_id": str(r["review_id"]),
                "agent": r["agent"],
                "verdict": r["verdict"],
                "reviewer": r["reviewer"],
                "comment": r["comment"] or "",
                "created_at": r["created_at"].isoformat() if r["created_at"] else "",
            }
            for r in rows
        ]

    @staticmethod
    def _to_result(row: asyncpg.Record, f_rows: list[asyncpg.Record]) -> ReviewResult:
        findings = [
            Finding(
                id=fr["id"],
                agent_type=AgentType(fr["agent_type"]),
                severity=Severity(fr["severity"]),
                category=fr["category"],
                summary=fr["summary"],
                file_path=fr["file_path"],
                line_start=fr["line_start"],
                line_end=fr["line_end"],
                suggestion=fr["suggestion"] or "",
                confidence=float(fr["confidence"]),
                rationale=fr["rationale"],
            )
            for fr in f_rows
        ]
        return ReviewResult(
            review_id=row["id"],
            repo=row["repo"],
            pr_number=row["pr_number"],
            head_sha=row["head_sha"],
            status=ReviewStatus(row["status"]),
            overall_confidence=float(row["overall_confidence"]),
            findings=findings,
            github_review_id=row["github_review_id"],
        )
