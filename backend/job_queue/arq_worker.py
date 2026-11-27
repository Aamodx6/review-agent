"""ARQ worker entry point and review job execution (L2, L3, L8)."""

from typing import Any
from uuid import uuid4

from core.workflow_engine import WorkflowEngine
from database.repository import ReviewRepository
from integrations.github_client import GitHubClient
from models.enums import ReviewStatus
from models.findings import ReviewResult
from models.webhook import PullRequestWebhook


async def execute_review_job(
    webhook: PullRequestWebhook,
    *,
    engine: WorkflowEngine,
    repo: ReviewRepository,
    github: GitHubClient,
) -> ReviewResult:
    """Run the orchestrator graph, persist truth, and auto-post if gate allows."""
    review_id = uuid4()
    out = await engine.run(
        str(review_id),
        {
            "review_id": str(review_id),
            "repo": webhook.repo,
            "pr_number": webhook.pr_number,
            "head_sha": webhook.head_sha,
            "diff": webhook.diff,
        },
    )
    result: ReviewResult = out["result"]
    if result.status == ReviewStatus.POSTED:
        gh_id = await github.post_review(result)
        result = result.model_copy(update={"github_review_id": gh_id})
    await repo.save_review(result)
    return result


async def run_review_task(ctx: dict[str, Any], payload: dict[str, Any]) -> str:
    """ARQ worker task wrapper."""
    webhook = PullRequestWebhook.model_validate(payload)
    result = await execute_review_job(
        webhook,
        engine=ctx["engine"],
        repo=ctx["repo"],
        github=ctx["github"],
    )
    return str(result.review_id)
