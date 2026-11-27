"""Hybrid vector + full-text retrieval over code_chunks (ADR-003)."""

import math
from dataclasses import dataclass
from typing import Any, Protocol

import asyncpg


@dataclass(frozen=True, slots=True)
class CodeChunk:
    repo: str
    path: str
    chunk_index: int
    content: str
    embedding: list[float]
    symbol: str | None = None


def reciprocal_rank_fusion(
    vector_ids: list[str],
    fts_ids: list[str],
    *,
    k: int = 60,
    limit: int = 5,
) -> list[str]:
    """Merge ranked ID lists from vector and keyword lanes via RRF."""
    scores: dict[str, float] = {}
    for rank, item_id in enumerate(vector_ids):
        scores[item_id] = scores.get(item_id, 0.0) + 1.0 / (k + rank + 1)
    for rank, item_id in enumerate(fts_ids):
        scores[item_id] = scores.get(item_id, 0.0) + 1.0 / (k + rank + 1)
    return [item_id for item_id, _ in sorted(scores.items(), key=lambda kv: kv[1], reverse=True)[:limit]]


class MemoryStore(Protocol):
    async def upsert_chunks(self, chunks: list[CodeChunk]) -> int: ...

    async def hybrid_search(
        self,
        repo: str,
        query_text: str,
        query_embedding: list[float],
        *,
        limit: int = 5,
    ) -> list[CodeChunk]: ...


class InMemoryMemoryStore:
    """In-memory hybrid cosine + keyword RRF store for tests and offline dev."""

    def __init__(self) -> None:
        self._chunks: dict[tuple[str, str, int], CodeChunk] = {}

    async def upsert_chunks(self, chunks: list[CodeChunk]) -> int:
        for chunk in chunks:
            self._chunks[(chunk.repo, chunk.path, chunk.chunk_index)] = chunk
        return len(chunks)

    async def hybrid_search(
        self,
        repo: str,
        query_text: str,
        query_embedding: list[float],
        *,
        limit: int = 5,
    ) -> list[CodeChunk]:
        repo_chunks = {f"{c.path}:{c.chunk_index}": c for c in self._chunks.values() if c.repo == repo}
        if not repo_chunks:
            return []

        def cosine(a: list[float], b: list[float]) -> float:
            dot = sum(x * y for x, y in zip(a, b, strict=False))
            na = math.sqrt(sum(x * x for x in a)) or 1.0
            nb = math.sqrt(sum(y * y for y in b)) or 1.0
            return dot / (na * nb)

        terms = {t.lower() for t in query_text.split() if len(t) > 2}
        vec_ranked = [
            cid
            for cid, _ in sorted(
                repo_chunks.items(),
                key=lambda kv: cosine(kv[1].embedding, query_embedding),
                reverse=True,
            )
        ]
        fts_ranked = [
            cid
            for cid, _ in sorted(
                repo_chunks.items(),
                key=lambda kv: sum(1 for t in terms if t in kv[1].content.lower()),
                reverse=True,
            )
        ]
        fused = reciprocal_rank_fusion(vec_ranked, fts_ranked, limit=limit)
        return [repo_chunks[cid] for cid in fused]


class TigerMemoryClient:
    """Postgres/TimescaleDB hybrid retrieval client using pgvectorscale DiskANN + GIN FTS."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def upsert_chunks(self, chunks: list[CodeChunk]) -> int:
        if not chunks:
            return 0
        sql = """
        INSERT INTO code_chunks (repo, path, symbol, chunk_index, content, embedding, token_count)
        VALUES ($1, $2, $3, $4, $5, $6::vector, $7)
        ON CONFLICT (repo, path, chunk_index) DO UPDATE
            SET symbol = EXCLUDED.symbol,
                content = EXCLUDED.content,
                embedding = EXCLUDED.embedding,
                token_count = EXCLUDED.token_count,
                updated_at = now()
        """
        async with self._pool.acquire() as conn:
            await conn.executemany(
                sql,
                [
                    (
                        c.repo,
                        c.path,
                        c.symbol,
                        c.chunk_index,
                        c.content,
                        f"[{','.join(str(x) for x in c.embedding)}]",
                        len(c.content.split()),
                    )
                    for c in chunks
                ],
            )
        return len(chunks)

    async def hybrid_search(
        self,
        repo: str,
        query_text: str,
        query_embedding: list[float],
        *,
        limit: int = 5,
    ) -> list[CodeChunk]:
        vec_literal = f"[{','.join(str(x) for x in query_embedding)}]"
        candidate_k = max(limit * 3, 15)
        async with self._pool.acquire() as conn:
            vec_rows = await conn.fetch(
                """
                SELECT id::text, repo, path, symbol, chunk_index, content
                FROM code_chunks
                WHERE repo = $1
                ORDER BY embedding <=> $2::vector
                LIMIT $3
                """,
                repo,
                vec_literal,
                candidate_k,
            )
            fts_rows = await conn.fetch(
                """
                SELECT id::text, repo, path, symbol, chunk_index, content
                FROM code_chunks
                WHERE repo = $1 AND content_tsv @@ plainto_tsquery('english', $2)
                ORDER BY ts_rank(content_tsv, plainto_tsquery('english', $2)) DESC
                LIMIT $3
                """,
                repo,
                query_text,
                candidate_k,
            )
        by_id: dict[str, Any] = {r["id"]: r for r in [*vec_rows, *fts_rows]}
        fused_ids = reciprocal_rank_fusion(
            [r["id"] for r in vec_rows],
            [r["id"] for r in fts_rows],
            limit=limit,
        )
        return [
            CodeChunk(
                repo=by_id[cid]["repo"],
                path=by_id[cid]["path"],
                symbol=by_id[cid]["symbol"],
                chunk_index=by_id[cid]["chunk_index"],
                content=by_id[cid]["content"],
                embedding=[],
            )
            for cid in fused_ids
            if cid in by_id
        ]
