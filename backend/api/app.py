"""FastAPI application wiring ingress, reviews, HITL, trace, and economics."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import asyncpg
import httpx
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from agents.base_agent import SpecialistAgent
from core.config import Settings
from core.exceptions import WebhookSignatureError
from core.workflow_engine import WorkflowEngine
from data.ingestion import FreshnessTracker, SourceFile, ingest_files
from database.pool import create_tiger_pool
from database.repository import InMemoryReviewRepository, ReviewRepository
from database.tiger_repository import TigerReviewRepository
from economics.budget import BudgetGuard
from economics.cost_repository import (
    CostRepository,
    InMemoryCostRepository,
    TigerCostRepository,
)
from integrations.github_client import FakeGitHubClient, GitHubClient, RestGitHubClient
from job_queue.arq_worker import execute_review_job
from memory.embedder import DeterministicHashEmbedder, Embedder, OpenAIEmbedder
from memory.tiger_client import InMemoryMemoryStore, MemoryStore, TigerMemoryClient
from models.enums import AgentType, HitlStatus
from models.webhook import PullRequestWebhook
from observability.drift import detect_drift
from observability.events import EventSink, InMemoryEventSink, TigerEventSink
from orchestrator.langgraph_engine import LangGraphWorkflowEngine
from reliability.idempotency import IdempotencyStore, InMemoryIdempotencyStore
from security.guards import has_prompt_injection
from tools.llm_client import LLMClient, OpenAILLMClient, RuleBasedFakeLLMClient
from webhook_receiver.validator import verify_github_signature


@dataclass
class AppContainer:
    settings: Settings
    idempotency: IdempotencyStore
    events: EventSink
    cost_repo: CostRepository
    review_repo: ReviewRepository
    github: GitHubClient
    engine: WorkflowEngine
    embedder: Embedder
    memory: MemoryStore
    freshness: FreshnessTracker


class HitlDecisionBody(BaseModel):
    reviewer: str
    comment: str = ""


class IngestFileItem(BaseModel):
    path: str
    content: str


class IngestRequest(BaseModel):
    repo: str
    files: list[IngestFileItem]


class ManualReviewRequest(BaseModel):
    repo: str
    pr_number: int = 1
    title: str = "Manual review"
    head_sha: str = "manual"
    diff: str


def build_default_container(
    settings: Settings | None = None,
    *,
    pool: asyncpg.Pool | None = None,
) -> AppContainer:
    cfg = settings or Settings()
    events: EventSink = TigerEventSink(pool) if pool else InMemoryEventSink()
    cost_repo: CostRepository = (
        TigerCostRepository(pool) if pool else InMemoryCostRepository(events)  # type: ignore[arg-type]
    )
    budget_guard = BudgetGuard(cost_repo, daily_cap_usd=cfg.daily_budget_usd)

    embedder: Embedder = (
        OpenAIEmbedder(cfg.openai_api_key)
        if cfg.openai_api_key and not cfg.openai_api_key.startswith("sk-...")
        else DeterministicHashEmbedder()
    )
    if cfg.openrouter_api_key:
        llm_client: LLMClient = OpenAILLMClient(
            cfg.openrouter_api_key,
            model=cfg.llm_model,
            base_url=cfg.openrouter_base_url,
        )
    elif cfg.openai_api_key and not cfg.openai_api_key.startswith("sk-..."):
        llm_client = OpenAILLMClient(cfg.openai_api_key)
    else:
        llm_client = RuleBasedFakeLLMClient()
    github: GitHubClient = (
        RestGitHubClient(cfg.github_token) if cfg.github_token else FakeGitHubClient()
    )
    memory: MemoryStore = TigerMemoryClient(pool) if pool else InMemoryMemoryStore()
    review_repo: ReviewRepository = TigerReviewRepository(pool) if pool else InMemoryReviewRepository()

    specialists = {
        agent_type: SpecialistAgent(
            agent_type=agent_type,
            budget_guard=budget_guard,
            embedder=embedder,
            memory_store=memory,
            llm_client=llm_client,
            event_sink=events,
        )
        for agent_type in (
            AgentType.SECURITY,
            AgentType.QUALITY,
            AgentType.TESTS,
            AgentType.DOCS,
        )
    }
    engine = LangGraphWorkflowEngine(
        specialists=specialists,
        event_sink=events,
        confidence_threshold=cfg.confidence_threshold,
    )
    return AppContainer(
        settings=cfg,
        idempotency=InMemoryIdempotencyStore(),
        events=events,
        cost_repo=cost_repo,
        review_repo=review_repo,
        github=github,
        engine=engine,
        embedder=embedder,
        memory=memory,
        freshness=FreshnessTracker(),
    )


def create_app(container: AppContainer | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        pool: asyncpg.Pool | None = None
        if container is None:
            cfg = Settings()
            if "localhost" not in cfg.tiger_database_url and "127.0.0.1" not in cfg.tiger_database_url:
                pool = await create_tiger_pool(cfg.tiger_database_url)
                application.state.deps = build_default_container(cfg, pool=pool)
        try:
            yield
        finally:
            if pool is not None:
                await pool.close()

    app = FastAPI(title="PR Review Agent", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.deps = container or build_default_container()

    def _deps() -> AppContainer:
        return app.state.deps  # type: ignore[no-any-return]

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/webhooks/github")
    async def github_webhook(
        request: Request,
        background_tasks: BackgroundTasks,
        x_hub_signature_256: str | None = Header(default=None),
        x_github_delivery: str | None = Header(default=None),
    ) -> dict[str, Any]:
        deps = _deps()
        body = await request.body()
        try:
            verify_github_signature(deps.settings.github_webhook_secret, body, x_hub_signature_256)
        except WebhookSignatureError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc

        delivery_id = x_github_delivery or ""
        if not delivery_id:
            raise HTTPException(status_code=400, detail="Missing X-GitHub-Delivery header")

        if await deps.idempotency.seen_or_mark(delivery_id):
            return {"status": "duplicate_ignored", "delivery_id": delivery_id}

        raw = json.loads(body.decode("utf-8"))
        pr = raw.get("pull_request", {})
        diff_text = raw.get("diff", "")
        if not diff_text and pr.get("diff_url"):
            try:
                headers = {"User-Agent": "PR-Review-Agent"}
                if deps.settings.github_token:
                    headers["Authorization"] = f"Bearer {deps.settings.github_token}"
                async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                    resp = await client.get(pr["diff_url"], headers=headers)
                    if resp.status_code == 200:
                        diff_text = resp.text
            except Exception:
                pass
        if has_prompt_injection(diff_text) or has_prompt_injection(pr.get("title", "")):
            raise HTTPException(status_code=400, detail="Potential prompt injection detected in PR payload")
        webhook = PullRequestWebhook(
            delivery_id=delivery_id,
            action=raw.get("action", "opened"),
            repo=raw["repository"]["full_name"],
            pr_number=pr["number"],
            head_sha=pr["head"]["sha"],
            title=pr.get("title", ""),
            diff=diff_text,
        )
        background_tasks.add_task(
            execute_review_job,
            webhook,
            engine=deps.engine,
            repo=deps.review_repo,
            github=deps.github,
        )
        return {"status": "queued", "delivery_id": delivery_id}

    @app.get("/reviews")
    async def list_reviews() -> list[dict[str, Any]]:
        reviews = await _deps().review_repo.list_reviews()
        return [r.model_dump(mode="json") for r in reviews]

    @app.post("/reviews/manual")
    async def run_manual_review(body: ManualReviewRequest) -> dict[str, Any]:
        if has_prompt_injection(body.diff) or has_prompt_injection(body.title):
            raise HTTPException(status_code=400, detail="Potential prompt injection detected in PR payload")
        deps = _deps()
        webhook = PullRequestWebhook(
            delivery_id=f"manual-{uuid4()}",
            action="manual",
            repo=body.repo,
            pr_number=body.pr_number,
            head_sha=body.head_sha,
            title=body.title,
            diff=body.diff,
        )
        result = await execute_review_job(
            webhook,
            engine=deps.engine,
            repo=deps.review_repo,
            github=deps.github,
        )
        return result.model_dump(mode="json")

    @app.get("/reviews/{review_id}")
    async def get_review(review_id: UUID) -> dict[str, Any]:
        review = await _deps().review_repo.get_review(review_id)
        if review is None:
            raise HTTPException(status_code=404, detail="Review not found")
        return review.model_dump(mode="json")

    @app.get("/reviews/{review_id}/trace")
    async def get_review_trace(review_id: UUID) -> list[dict[str, Any]]:
        events = await _deps().events.list_for_review(review_id)
        return [e.model_dump(mode="json") for e in events]

    @app.get("/hitl/queue")
    async def list_hitl_queue() -> list[dict[str, Any]]:
        return await _deps().review_repo.list_hitl_queue()

    @app.post("/hitl/{review_id}/approve")
    async def approve_hitl(review_id: UUID, body: HitlDecisionBody) -> dict[str, Any]:
        deps = _deps()
        updated = await deps.review_repo.decide_hitl(
            review_id, status=HitlStatus.APPROVED, reviewer=body.reviewer, comment=body.comment
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Review not found")
        gh_id = await deps.github.post_review(updated)
        updated = updated.model_copy(update={"github_review_id": gh_id})
        await deps.review_repo.save_review(updated)
        return updated.model_dump(mode="json")

    @app.post("/hitl/{review_id}/reject")
    async def reject_hitl(review_id: UUID, body: HitlDecisionBody) -> dict[str, Any]:
        updated = await _deps().review_repo.decide_hitl(
            review_id, status=HitlStatus.REJECTED, reviewer=body.reviewer, comment=body.comment
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Review not found")
        return updated.model_dump(mode="json")

    @app.post("/hitl/{review_id}/dispute")
    async def dispute_hitl(review_id: UUID, body: HitlDecisionBody) -> dict[str, Any]:
        updated = await _deps().review_repo.decide_hitl(
            review_id, status=HitlStatus.DISPUTED, reviewer=body.reviewer, comment=body.comment
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Review not found")
        return updated.model_dump(mode="json")

    @app.post("/memory/ingest")
    async def ingest_repo_files(body: IngestRequest) -> dict[str, int]:
        deps = _deps()
        count = await ingest_files(
            repo=body.repo,
            files=[SourceFile(path=f.path, content=f.content) for f in body.files],
            embedder=deps.embedder,
            store=deps.memory,
            freshness=deps.freshness,
        )
        return {"chunks_upserted": count}

    @app.get("/economics/health")
    async def economics_health() -> dict[str, Any]:
        deps = _deps()
        return {
            "daily_spend_usd": round(await deps.cost_repo.daily_spend_usd(), 6),
            "daily_budget_usd": deps.settings.daily_budget_usd,
            "agents": await deps.cost_repo.agent_health_summary(),
        }

    @app.get("/economics/drift")
    async def economics_drift() -> list[dict[str, Any]]:
        feedback = getattr(_deps().review_repo, "feedback", [])
        return [
            {"agent": a.agent, "rejection_rate": a.rejection_rate, "sample_count": a.sample_count}
            for a in detect_drift(feedback)
        ]

    return app


app = create_app()
