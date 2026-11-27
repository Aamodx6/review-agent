"""Cost and health queries over continuous aggregates (ADR-003, ADR-004)."""

from datetime import UTC, datetime
from typing import Any, Protocol

import asyncpg

from observability.events import InMemoryEventSink


class CostRepository(Protocol):
    async def daily_spend_usd(self) -> float: ...

    async def agent_health_summary(self) -> list[dict[str, Any]]: ...


class InMemoryCostRepository:
    """Computes spend and per-agent health from InMemoryEventSink."""

    def __init__(self, sink: InMemoryEventSink) -> None:
        self._sink = sink

    async def daily_spend_usd(self) -> float:
        today = datetime.now(UTC).date()
        return sum(
            e.cost_usd or 0.0
            for e in self._sink.events
            if e.ts.astimezone(UTC).date() == today
        )

    async def agent_health_summary(self) -> list[dict[str, Any]]:
        grouped: dict[str, dict[str, Any]] = {}
        for e in self._sink.events:
            bucket = grouped.setdefault(
                e.agent.value,
                {"agent": e.agent.value, "llm_calls": 0, "cost_usd": 0.0, "latencies": []},
            )
            if e.event_type.value == "llm.call":
                bucket["llm_calls"] += 1
            bucket["cost_usd"] += e.cost_usd or 0.0
            if e.latency_ms is not None:
                bucket["latencies"].append(e.latency_ms)

        summary: list[dict[str, Any]] = []
        for item in grouped.values():
            lats = sorted(item["latencies"])
            p95 = lats[int(0.95 * (len(lats) - 1))] if lats else 0
            summary.append(
                {
                    "agent": item["agent"],
                    "llm_calls": item["llm_calls"],
                    "cost_usd": round(item["cost_usd"], 6),
                    "p95_ms": p95,
                }
            )
        return summary


class TigerCostRepository:
    """Reads continuous aggregate agent_health_1m from Tiger Cloud."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def daily_spend_usd(self) -> float:
        async with self._pool.acquire() as conn:
            val = await conn.fetchval(
                """
                SELECT COALESCE(SUM(cost_usd), 0)
                FROM agent_health_1m
                WHERE bucket >= date_trunc('day', now() AT TIME ZONE 'UTC')
                """
            )
        return float(val or 0.0)

    async def agent_health_summary(self) -> list[dict[str, Any]]:
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT agent,
                       COALESCE(SUM(llm_calls), 0) AS llm_calls,
                       COALESCE(SUM(cost_usd), 0)  AS cost_usd,
                       COALESCE(MAX(p95_ms), 0)    AS p95_ms
                FROM agent_health_1m
                WHERE bucket >= now() - INTERVAL '24 hours'
                GROUP BY agent
                ORDER BY agent
                """
            )
        return [
            {
                "agent": r["agent"],
                "llm_calls": int(r["llm_calls"]),
                "cost_usd": float(r["cost_usd"]),
                "p95_ms": float(r["p95_ms"]),
            }
            for r in rows
        ]
