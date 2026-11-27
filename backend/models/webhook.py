"""GitHub pull_request webhook payload contract."""

from pydantic import BaseModel


class PullRequestWebhook(BaseModel):
    """Minimal validated fields extracted from a GitHub pull_request event."""

    delivery_id: str
    action: str
    repo: str
    pr_number: int
    head_sha: str
    title: str = ""
    diff: str = ""
