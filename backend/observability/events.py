"""Append-only events spine recording spans, LLM calls, and decisions."""

import json
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID, uuid4

import asyncpg
from pydantic import BaseModel, Field

from models.enums import AgentType, EventType


class AgentEvent(BaseModel):
    """Single row on the agent_events hypertable."""

    ts: datetime = Field(default_factory=lambda: datetime.now(UTC))
    review_id: UUID
    agent: AgentType
    span_id: UUID = Field(default_factory=uuid4)
    parent_span: UUID | None = None
    event_type: EventType
    model: str | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost_usd: float | None = None
    latency_ms: int | None = None
    outcome: str | None = None
    confidence: float | None = None
    payload: dict[str, Any] | None = None


class EventSink(Protocol):
    async def emit(self, event: AgentEvent) -> None: ...

    async def list_for_review(self, review_id: UUID) -> list[AgentEvent]: ...


class InMemoryEventSink:
    """In-memory append-only event stream for tests and offline dev."""

    def __init__(self) -> None:
        self.events: list[AgentEvent] = []

    async def emit(self, event: AgentEvent) -> None:
        self.events.append(event)

    async def list_for_review(self, review_id: UUID) -> list[AgentEvent]:
        return sorted((e for e in self.events if e.review_id == review_id), key=lambda e: e.ts)


class TigerEventSink:
    """Writes and reads AgentEvent rows against the agent_events hypertable."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def emit(self, event: AgentEvent) -> None:
        sql = """
        INSERT INTO agent_events (
            ts, review_id, agent, span_id, parent_span, event_type,
            model, tokens_in, tokens_out, cost_usd, latency_ms, outcome, confidence, payload
        ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14::jsonb)
        """
        async with self._pool.acquire() as conn:
            await conn.execute(
                sql,
                event.ts,
                event.review_id,
                event.agent.value,
                event.span_id,
                event.parent_span,
                event.event_type.value,
                event.model,
                event.tokens_in,
                event.tokens_out,
                event.cost_usd,
                event.latency_ms,
                event.outcome,
                event.confidence,
                json.dumps(event.payload) if event.payload is not None else None,
            )

    async def list_for_review(self, review_id: UUID) -> list[AgentEvent]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM agent_events WHERE review_id = $1 ORDER BY ts ASC",
                review_id,
            )
        return [
            AgentEvent(
                ts=r["ts"],
                review_id=r["review_id"],
                agent=AgentType(r["agent"]),
                span_id=r["span_id"],
                parent_span=r["parent_span"],
                event_type=EventType(r["event_type"]),
                model=r["model"],
                tokens_in=r["tokens_in"],
                tokens_out=r["tokens_out"],
                cost_usd=float(r["cost_usd"]) if r["cost_usd"] is not None else None,
                latency_ms=r["latency_ms"],
                outcome=r["outcome"],
                confidence=float(r["confidence"]) if r["confidence"] is not None else None,
                payload=json.loads(r["payload"]) if isinstance(r["payload"], str) else r["payload"],
            )
            for r in rows
        ]
