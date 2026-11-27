"""GitHub REST integration with retry and offline fake."""

from typing import Any, Protocol

import httpx

from models.findings import ReviewResult
from reliability.retry import with_retry


class GitHubClient(Protocol):
    async def post_review(self, result: ReviewResult) -> int: ...


class FakeGitHubClient:
    """In-memory GitHub client for tests and offline dry-runs."""

    def __init__(self) -> None:
        self.posted: list[ReviewResult] = []

    async def post_review(self, result: ReviewResult) -> int:
        self.posted.append(result)
        return 1000 + len(self.posted)


class RestGitHubClient:
    """Posts structured PR reviews via GitHub REST API."""

    def __init__(self, token: str) -> None:
        self._token = token

    async def post_review(self, result: ReviewResult) -> int:
        url = f"https://api.github.com/repos/{result.repo}/pulls/{result.pr_number}/reviews"
        comments: list[dict[str, Any]] = [
            {
                "path": f.file_path,
                "line": f.line_end,
                "body": f"**[{f.severity.value} · {f.agent_type.value}]** {f.summary}\n\n{f.rationale}",
            }
            for f in result.findings
        ]
        payload = {
            "commit_id": result.head_sha,
            "body": f"Automated PR Review (confidence: {result.overall_confidence:.2f}, findings: {len(result.findings)})",
            "event": "COMMENT",
            "comments": comments,
        }
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
        }

        async def _send() -> int:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, json=payload, headers=headers)
                resp.raise_for_status()
                return int(resp.json()["id"])

        return await with_retry(_send, attempts=3)
