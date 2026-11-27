"""Redis-backed idempotency store using SET NX EX."""

import redis.asyncio as aioredis


class RedisIdempotencyStore:
    """Tracks X-GitHub-Delivery keys in Redis with a 24h TTL."""

    def __init__(self, client: aioredis.Redis, *, ttl_seconds: int = 86400) -> None:
        self._client = client
        self._ttl = ttl_seconds

    async def seen_or_mark(self, key: str) -> bool:
        was_set = await self._client.set(f"idemp:{key}", "1", ex=self._ttl, nx=True)
        return not bool(was_set)
