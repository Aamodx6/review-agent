"""Tests for hybrid retrieval, BudgetGuard, events spine, and specialist agents."""

from uuid import uuid4

import pytest

from agents.base_agent import SpecialistAgent
from core.exceptions import BudgetExceededError
from economics.budget import BudgetGuard
from economics.cost_repository import InMemoryCostRepository
from memory.embedder import DeterministicHashEmbedder
from memory.tiger_client import CodeChunk, InMemoryMemoryStore
from models.enums import AgentType, EventType, Severity
from observability.events import AgentEvent, InMemoryEventSink
from tools.llm_client import RuleBasedFakeLLMClient


async def test_hybrid_search_returns_relevant_code_chunk() -> None:
    embedder = DeterministicHashEmbedder()
    store = InMemoryMemoryStore()
    c1 = CodeChunk(
        repo="acme/shop",
        path="billing/stripe.py",
        chunk_index=0,
        content="def charge_customer(customer_id): pass",
        embedding=await embedder.embed("charge_customer billing stripe"),
    )
    c2 = CodeChunk(
        repo="acme/shop",
        path="auth/session.py",
        chunk_index=0,
        content="def refresh_session(token): pass",
        embedding=await embedder.embed("refresh_session auth token"),
    )
    await store.upsert_chunks([c1, c2])

    q_vec = await embedder.embed("charge_customer")
    results = await store.hybrid_search("acme/shop", "charge_customer", q_vec, limit=1)
    assert len(results) == 1
    assert results[0].path == "billing/stripe.py"


async def test_budget_guard_blocks_when_daily_cap_exceeded() -> None:
    sink = InMemoryEventSink()
    await sink.emit(
        AgentEvent(
            review_id=uuid4(),
            agent=AgentType.SECURITY,
            event_type=EventType.LLM_CALL,
            cost_usd=5.5,
        )
    )
    guard = BudgetGuard(InMemoryCostRepository(sink), daily_cap_usd=5.0)
    with pytest.raises(BudgetExceededError):
        await guard.check_or_raise()


async def test_specialist_agent_grounds_and_emits_events() -> None:
    sink = InMemoryEventSink()
    guard = BudgetGuard(InMemoryCostRepository(sink), daily_cap_usd=10.0)
    embedder = DeterministicHashEmbedder()
    memory = InMemoryMemoryStore()
    await memory.upsert_chunks(
        [
            CodeChunk(
                repo="acme/shop",
                path="app/db.py",
                chunk_index=0,
                content="def query_user(uid): return execute('SELECT * FROM users WHERE id = %s', uid)",
                embedding=await embedder.embed("SELECT users query_user"),
            )
        ]
    )
    agent = SpecialistAgent(
        agent_type=AgentType.SECURITY,
        budget_guard=guard,
        embedder=embedder,
        memory_store=memory,
        llm_client=RuleBasedFakeLLMClient(),
        event_sink=sink,
    )

    review_id = uuid4()
    findings = await agent.run(
        review_id=review_id,
        repo="acme/shop",
        diff='def bad(uid): return execute(f"SELECT * FROM users WHERE id = {uid}")',
    )
    assert len(findings) == 1
    assert findings[0].severity == Severity.CRITICAL
    events = await sink.list_for_review(review_id)
    assert [e.event_type for e in events] == [
        EventType.SPAN_START,
        EventType.LLM_CALL,
        EventType.SPAN_END,
    ]
