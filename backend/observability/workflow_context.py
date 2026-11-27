"""ContextVar workflow correlation for cross-cutting observability (Phase 10)."""

from contextvars import ContextVar

current_review_id: ContextVar[str | None] = ContextVar("current_review_id", default=None)
