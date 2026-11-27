"""Tests for core contracts and reliability mechanics."""

import asyncio
from uuid import uuid4

import pytest
from pydantic import ValidationError

from core.exceptions import CircuitOpenError
from models.enums import AgentType, ReviewStatus, Severity
from models.findings import Finding, ReviewResult
from reliability.circuit_breaker import CircuitBreaker
from reliability.idempotency import InMemoryIdempotencyStore
from reliability.retry import with_retry
from reliability.timeout import with_timeout


def test_finding_validates_confidence_and_lines() -> None:
    finding = Finding(
        agent_type=AgentType.SECURITY,
        severity=Severity.CRITICAL,
        category="sql-injection",
        summary="Unsanitized SQL interpolation",
        file_path="app/db.py",
        line_start=12,
        line_end=15,
        confidence=0.92,
        rationale="User input concatenated directly into query string.",
    )
    assert finding.severity == Severity.CRITICAL
    with pytest.raises(ValidationError):
        Finding(
            agent_type=AgentType.QUALITY,
            severity=Severity.LOW,
            category="style",
            summary="Bad confidence",
            file_path="app/db.py",
            line_start=1,
            line_end=1,
            confidence=1.5,
            rationale="Invalid",
        )


def test_review_result_contract() -> None:
    res = ReviewResult(
        review_id=uuid4(),
        repo="acme/shop",
        pr_number=42,
        head_sha="abc123",
        status=ReviewStatus.POSTED,
        overall_confidence=0.88,
    )
    assert res.status == ReviewStatus.POSTED


async def test_retry_succeeds_after_transient_failures() -> None:
    calls = 0

    async def flaky() -> str:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise RuntimeError("transient")
        return "ok"

    assert await with_retry(flaky, attempts=3, base_delay_s=0.001) == "ok"
    assert calls == 3


async def test_circuit_breaker_opens_and_rejects() -> None:
    cb = CircuitBreaker(failure_threshold=2, recovery_timeout_s=60.0)

    async def fail() -> None:
        raise RuntimeError("boom")

    for _ in range(2):
        with pytest.raises(RuntimeError):
            await cb.call(fail)

    with pytest.raises(CircuitOpenError):
        await cb.call(fail)


async def test_idempotency_store_marks_duplicate() -> None:
    store = InMemoryIdempotencyStore()
    assert await store.seen_or_mark("deliv-1") is False
    assert await store.seen_or_mark("deliv-1") is True


async def test_timeout_raises_on_slow_coroutine() -> None:
    async def slow() -> None:
        await asyncio.sleep(0.2)

    with pytest.raises(asyncio.TimeoutError):
        await with_timeout(slow(), timeout_s=0.01)
