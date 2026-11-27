"""Idempotency key tracking for webhook ingress."""

from typing import Protocol


class IdempotencyStore(Protocol):
    async def seen_or_mark(self, key: str) -> bool: ...


class InMemoryIdempotencyStore:
    """Process-local idempotency store for tests and single-instance dev."""

    def __init__(self) -> None:
        self._keys: set[str] = set()

    async def seen_or_mark(self, key: str) -> bool:
        """Return True if key was already seen; otherwise record it and return False."""
        if key in self._keys:
            return True
        self._keys.add(key)
        return False
