"""Structured Finding and ReviewResult contracts."""

from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from models.enums import AgentType, ReviewStatus, Severity


class Finding(BaseModel):
    """Unit of review output emitted by a specialist and merged by the aggregator."""

    id: UUID = Field(default_factory=uuid4)
    agent_type: AgentType
    severity: Severity
    category: str
    summary: str
    file_path: str
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    suggestion: str = ""
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str


class ReviewResult(BaseModel):
    """Aggregated outcome for a pull request review."""

    review_id: UUID
    repo: str
    pr_number: int
    head_sha: str
    status: ReviewStatus
    overall_confidence: float = Field(ge=0.0, le=1.0)
    findings: list[Finding] = Field(default_factory=list)
    hitl_reason: str | None = None
    github_review_id: int | None = None
