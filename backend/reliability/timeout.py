"""Timeout guard using stdlib asyncio.wait_for."""

import asyncio
from collections.abc import Awaitable


async def with_timeout[T](coro: Awaitable[T], timeout_s: float) -> T:
    """Execute awaitable with a hard timeout."""
    return await asyncio.wait_for(coro, timeout=timeout_s)
