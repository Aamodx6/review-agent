"""Minimal circuit breaker for external provider/API calls."""

import time
from collections.abc import Awaitable, Callable
from typing import TypeVar

from core.exceptions import CircuitOpenError

T = TypeVar("T")


class CircuitBreaker:
    """Opens after consecutive failures and resets after cooldown."""

    def __init__(self, failure_threshold: int = 3, recovery_timeout_s: float = 30.0) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_timeout_s = recovery_timeout_s
        self._failures = 0
        self._opened_at: float | None = None

    @property
    def is_open(self) -> bool:
        if self._opened_at is None:
            return False
        if time.monotonic() - self._opened_at >= self.recovery_timeout_s:
            self._opened_at = None
            self._failures = 0
            return False
        return True

    async def call(self, fn: Callable[[], Awaitable[T]]) -> T:
        if self.is_open:
            raise CircuitOpenError("Circuit breaker is open")
        try:
            result = await fn()
        except Exception:
            self._failures += 1
            if self._failures >= self.failure_threshold:
                self._opened_at = time.monotonic()
            raise
        self._failures = 0
        self._opened_at = None
        return result
