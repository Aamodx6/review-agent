"""Exponential-backoff retry helper."""

import asyncio
from collections.abc import Awaitable, Callable


async def with_retry[T](
    fn: Callable[[], Awaitable[T]],
    *,
    attempts: int = 3,
    base_delay_s: float = 0.05,
    retry_on: tuple[type[BaseException], ...] = (Exception,),
) -> T:
    """Retry an async callable with exponential backoff."""
    last_err: BaseException | None = None
    for attempt in range(attempts):
        try:
            return await fn()
        except retry_on as exc:
            last_err = exc
            if attempt + 1 < attempts:
                await asyncio.sleep(base_delay_s * (2**attempt))
    assert last_err is not None
    raise last_err
