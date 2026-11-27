"""Specialist agents sharing a single grounded, instrumented base (L1, L3, L4, L6)."""

import time
from uuid import UUID, uuid4

from economics.budget import BudgetGuard
from memory.embedder import Embedder
from memory.tiger_client import MemoryStore
from models.enums import AgentType, EventType
from models.findings import Finding
from observability.events import AgentEvent, EventSink
from tools.llm_client import LLMClient

SPECIALIST_PROMPTS: dict[AgentType, str] = {
    AgentType.SECURITY: "You are a skeptical security reviewer. Cite exact lines for injection, secrets, auth bypass, or unsafe deserialization.",
    AgentType.QUALITY: "You are a senior code quality reviewer. Focus on correctness bugs, logic errors, and unnecessary complexity.",
    AgentType.TESTS: "You are a testing reviewer. Identify untested edge conditions, missing tests, and brittle assertions.",
    AgentType.DOCS: "You are a documentation reviewer. Flag missing docstrings, outdated comments, and unexplained public APIs.",
}


class SpecialistAgent:
    """Runs one grounded specialist pass with BudgetGuard and events spine emission."""

    def __init__(
        self,
        *,
        agent_type: AgentType,
        budget_guard: BudgetGuard,
        embedder: Embedder,
        memory_store: MemoryStore,
        llm_client: LLMClient,
        event_sink: EventSink,
    ) -> None:
        self.agent_type = agent_type
        self._budget = budget_guard
        self._embedder = embedder
        self._memory = memory_store
        self._llm = llm_client
        self._events = event_sink

    async def run(self, *, review_id: UUID, repo: str, diff: str) -> list[Finding]:
        span_id = uuid4()
        start_ms = time.monotonic()
        await self._events.emit(
            AgentEvent(review_id=review_id, agent=self.agent_type, span_id=span_id, event_type=EventType.SPAN_START)
        )

        await self._budget.check_or_raise()

        query_vec = await self._embedder.embed(diff)
        chunks = await self._memory.hybrid_search(repo, diff, query_vec, limit=5)
        context_snippets = [f"[{c.path}:{c.chunk_index}]\n{c.content}" for c in chunks]

        llm_resp = await self._llm.review_diff(
            agent_type=self.agent_type,
            system_prompt=SPECIALIST_PROMPTS[self.agent_type],
            diff=diff,
            context_snippets=context_snippets,
        )
        latency_ms = int((time.monotonic() - start_ms) * 1000)

        await self._events.emit(
            AgentEvent(
                review_id=review_id,
                agent=self.agent_type,
                parent_span=span_id,
                event_type=EventType.LLM_CALL,
                model=llm_resp.model,
                tokens_in=llm_resp.tokens_in,
                tokens_out=llm_resp.tokens_out,
                cost_usd=llm_resp.cost_usd,
                latency_ms=latency_ms,
                payload={"chunks_retrieved": len(chunks), "findings_count": len(llm_resp.findings)},
            )
        )
        await self._events.emit(
            AgentEvent(
                review_id=review_id,
                agent=self.agent_type,
                span_id=span_id,
                event_type=EventType.SPAN_END,
                latency_ms=latency_ms,
            )
        )
        return llm_resp.findings
