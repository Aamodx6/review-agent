"""Specialist agents sharing a single grounded, instrumented base (L1, L3, L4, L6)."""

import time
from uuid import UUID, uuid4

from economics.budget import BudgetGuard
from memory.embedder import Embedder
from memory.tiger_client import MemoryStore
from models.enums import AgentType, EventType
from models.findings import Finding
from observability.events import AgentEvent, EventSink
from observability.workflow_context import current_review_id
from prompts.registry import PromptRegistry
from security.guards import mask_secrets
from tools.llm_client import LLMClient
from tools.model_router import ModelRouter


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
        prompts: PromptRegistry | None = None,
        model_router: ModelRouter | None = None,
    ) -> None:
        self.agent_type = agent_type
        self._budget = budget_guard
        self._embedder = embedder
        self._memory = memory_store
        self._llm = llm_client
        self._events = event_sink
        self._prompts = prompts or PromptRegistry()
        self._router = model_router or ModelRouter()

    async def run(self, *, review_id: UUID, repo: str, diff: str) -> list[Finding]:
        token = current_review_id.set(str(review_id))
        span_id = uuid4()
        start_ms = time.monotonic()
        try:
            await self._events.emit(
                AgentEvent(review_id=review_id, agent=self.agent_type, span_id=span_id, event_type=EventType.SPAN_START)
            )
            try:
                await self._budget.check_or_raise()

                safe_diff = mask_secrets(diff)
                query_vec = await self._embedder.embed(safe_diff)
                chunks = await self._memory.hybrid_search(repo, safe_diff, query_vec, limit=5)
                context_snippets = [f"[{c.path}:{c.chunk_index}]\n{mask_secrets(c.content)}" for c in chunks]
                prompt = self._prompts.get(self.agent_type)

                llm_resp = await self._llm.review_diff(
                    agent_type=self.agent_type,
                    system_prompt=prompt.system_prompt,
                    diff=safe_diff,
                    context_snippets=context_snippets,
                )
            except Exception as exc:
                latency_ms = int((time.monotonic() - start_ms) * 1000)
                await self._events.emit(
                    AgentEvent(
                        review_id=review_id,
                        agent=self.agent_type,
                        span_id=span_id,
                        event_type=EventType.SPAN_END,
                        latency_ms=latency_ms,
                        outcome="error",
                        payload={"error_type": type(exc).__name__, "error": str(exc)},
                    )
                )
                raise
            latency_ms = int((time.monotonic() - start_ms) * 1000)

            await self._events.emit(
                AgentEvent(
                    review_id=review_id,
                    agent=self.agent_type,
                    parent_span=span_id,
                    event_type=EventType.LLM_CALL,
                    model=self._router.model_for(self.agent_type) if llm_resp.model != "fake-deterministic-v1" else llm_resp.model,
                    tokens_in=llm_resp.tokens_in,
                    tokens_out=llm_resp.tokens_out,
                    cost_usd=llm_resp.cost_usd,
                    latency_ms=latency_ms,
                    payload={
                        "prompt_version": prompt.version,
                        "chunks_retrieved": len(chunks),
                        "findings_count": len(llm_resp.findings),
                    },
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
        finally:
            current_review_id.reset(token)
