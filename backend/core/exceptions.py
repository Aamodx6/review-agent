"""Shared domain exceptions for the PR Review Agent."""


class ReviewAgentError(Exception):
    """Base exception for all review agent errors."""


class BudgetExceededError(ReviewAgentError):
    """Raised by BudgetGuard when daily spend meets or exceeds the cap."""


class WebhookSignatureError(ReviewAgentError):
    """Raised when GitHub HMAC-SHA256 signature verification fails."""


class CircuitOpenError(ReviewAgentError):
    """Raised when a circuit breaker is open and rejects calls."""


class WorkflowNotFoundError(ReviewAgentError):
    """Raised when a requested workflow state does not exist."""
