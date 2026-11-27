"""Embedding providers for 256-dim code chunk vectors."""

import hashlib
import math
from typing import Protocol

from openai import AsyncOpenAI


class Embedder(Protocol):
    async def embed(self, text: str) -> list[float]: ...


class OpenAIEmbedder:
    """Uses text-embedding-3-large truncated to 256 dimensions."""

    def __init__(self, api_key: str, model: str = "text-embedding-3-large") -> None:
        self._client = AsyncOpenAI(api_key=api_key)
        self._model = model

    async def embed(self, text: str) -> list[float]:
        resp = await self._client.embeddings.create(model=self._model, input=text, dimensions=256)
        return list(resp.data[0].embedding)


class DeterministicHashEmbedder:
    """Offline 256-dim normalized embedder for tests and local dry-runs."""

    async def embed(self, text: str) -> list[float]:
        vec = [0.0] * 256
        for token in text.lower().split():
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:2], "big") % 256
            sign = 1.0 if digest[2] % 2 == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]
