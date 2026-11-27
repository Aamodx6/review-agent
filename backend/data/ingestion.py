"""Code-chunk ingestion and SHA-256 freshness tracking (Phases 6 & 14)."""

import hashlib
from dataclasses import dataclass

from memory.embedder import Embedder
from memory.tiger_client import CodeChunk, MemoryStore


@dataclass(frozen=True, slots=True)
class SourceFile:
    path: str
    content: str


def chunk_source(content: str, *, max_lines: int = 40) -> list[str]:
    """Split source text into fixed-line chunks."""
    lines = content.splitlines()
    if not lines:
        return []
    return [
        "\n".join(lines[i : i + max_lines])
        for i in range(0, len(lines), max_lines)
    ]


class FreshnessTracker:
    """Tracks content hashes per (repo, path) to skip unchanged files."""

    def __init__(self) -> None:
        self._hashes: dict[tuple[str, str], str] = {}

    def is_stale(self, repo: str, path: str, content: str) -> bool:
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        return self._hashes.get((repo, path)) != digest

    def mark_indexed(self, repo: str, path: str, content: str) -> None:
        self._hashes[(repo, path)] = hashlib.sha256(content.encode("utf-8")).hexdigest()


async def ingest_files(
    *,
    repo: str,
    files: list[SourceFile],
    embedder: Embedder,
    store: MemoryStore,
    freshness: FreshnessTracker,
) -> int:
    """Embed and upsert only changed files into code_chunks."""
    chunks: list[CodeChunk] = []
    changed: list[SourceFile] = []
    for f in files:
        if not freshness.is_stale(repo, f.path, f.content):
            continue
        changed.append(f)
        for idx, text in enumerate(chunk_source(f.content)):
            vec = await embedder.embed(text)
            chunks.append(
                CodeChunk(
                    repo=repo,
                    path=f.path,
                    chunk_index=idx,
                    content=text,
                    embedding=vec,
                )
            )
    count = await store.upsert_chunks(chunks)
    for f in changed:
        freshness.mark_indexed(repo, f.path, f.content)
    return count
