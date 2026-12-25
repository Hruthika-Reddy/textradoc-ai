"""The retrieval pipeline: embed -> dense + keyword -> RRF -> re-rank -> parents."""

from __future__ import annotations

import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.models import ChunkType, FileType
from app.repositories.chunks import ChunkRow, ChunkSearchRepository
from app.services.embeddings.base import EmbeddingProvider
from app.services.reranker import Reranker
from app.services.retrieval.fusion import reciprocal_rank_fusion
from app.services.retrieval.keywords import keyword_query
from app.services.retrieval.scope import SearchScope
from app.services.tokenization import ApproximateTokenizer, Tokenizer


@dataclass(slots=True)
class RetrievedChunk:
    """A child chunk with its relevance score (re-ranker probability or similarity)."""

    row: ChunkRow
    score: float

    @property
    def passage(self) -> str:
        """What the re-ranker reads: heading path for context, then the text."""
        heading = " > ".join(self.row.heading_path)
        return f"{heading}\n{self.row.content}" if heading else self.row.content


@dataclass(slots=True)
class Source:
    """One numbered source shown to the LLM and cited as ``[index]``.

    Children that share a parent section are merged into one source: the LLM reads
    the parent section, and the viewer highlights every matching child passage.
    """

    index: int
    document_id: uuid.UUID
    document_title: str
    file_type: FileType
    heading_path: list[str]
    context: str
    chunks: list[RetrievedChunk] = field(default_factory=list)

    @property
    def score(self) -> float:
        """Best child score."""
        return max(c.score for c in self.chunks)

    @property
    def primary(self) -> ChunkRow:
        """The best-scoring child (its location is where a citation jumps to)."""
        return max(self.chunks, key=lambda c: c.score).row

    @property
    def page(self) -> int | None:
        """First page of the best passage."""
        return self.primary.page_start

    def citation(self) -> dict[str, Any]:
        """JSON stored on the assistant message and sent to the UI."""
        bboxes = [box for c in self.chunks for box in c.row.bboxes]
        primary = self.primary
        snippet = primary.content if len(primary.content) <= 300 else primary.content[:297] + "..."
        return {
            "index": self.index,
            "chunk_id": str(primary.id),
            "chunk_ids": [str(c.row.id) for c in self.chunks],
            "document_id": str(self.document_id),
            "document_title": self.document_title,
            "file_type": str(self.file_type),
            "page": primary.page_start,
            "page_end": primary.page_end,
            "heading_path": self.heading_path,
            "chunk_type": str(primary.chunk_type),
            "bboxes": bboxes,
            "snippet": snippet,
            "score": round(self.score, 4),
        }


@dataclass(slots=True)
class RetrievalResult:
    """Sources for the answer plus diagnostics."""

    sources: list[Source]
    candidates: list[RetrievedChunk]  # re-ranked, best first (also below the gate)
    top_score: float | None
    found: bool
    retrieval_ms: int
    rerank_ms: int

    @property
    def num_chunks(self) -> int:
        """Child chunks used as context."""
        return sum(len(s.chunks) for s in self.sources)


def select_sources(
    scored: list[RetrievedChunk], threshold: float, cfg: RetrievalConfig
) -> list[RetrievedChunk]:
    """Passages for the LLM, best first.

    The best ``min_sources`` always go in: a cross-encoder scores each passage against
    the *whole* question, so for "When can I fly business class, and what is the hotel
    limit?" the passage that answers only the second half scores near zero. Beyond
    those, weak hits next to a strong one add noise, so only passages within reach of
    the gate (half of it) are added, up to ``top_k``.
    """
    floor = min(cfg.min_sources, cfg.top_k)
    return [
        chunk for rank, chunk in enumerate(scored) if rank < floor or chunk.score >= threshold / 2
    ][: cfg.top_k]


@dataclass(frozen=True, slots=True)
class RetrievalConfig:
    """Knobs (normally from settings; evaluation runs override them)."""

    candidates: int = 30
    rerank_top_n: int = 30
    top_k: int = 6
    min_score: float = 0.02
    min_similarity: float = 0.45
    min_sources: int = 3
    rrf_k: int = 60
    ef_search: int = 100
    iterative_scan: bool = True
    max_context_tokens: int = 8000
    use_keyword: bool = True
    use_reranker: bool = True

    @classmethod
    def from_settings(cls, settings: Settings) -> RetrievalConfig:
        """Defaults from the environment."""
        return cls(
            candidates=settings.retrieval_candidates,
            rerank_top_n=settings.rerank_top_n,
            top_k=settings.retrieval_top_k,
            min_score=settings.retrieval_min_score,
            min_similarity=settings.retrieval_min_similarity,
            min_sources=settings.retrieval_min_sources,
            rrf_k=settings.rrf_k,
            ef_search=settings.hnsw_ef_search,
            iterative_scan=settings.hnsw_iterative_scan,
            max_context_tokens=settings.max_context_tokens,
            use_reranker=settings.reranker_enabled,
        )


class ChunkStore(Protocol):
    """Where child/parent chunks are searched (Postgres normally, in memory for experiments)."""

    async def dense_search(
        self,
        vector: Sequence[float],
        scope: SearchScope,
        *,
        limit: int,
        ef_search: int = 100,
        iterative_scan: bool = False,
    ) -> list[tuple[uuid.UUID, float]]:
        """Nearest children as ``(id, cosine similarity)``."""
        ...

    async def keyword_search(
        self, keywords: str, scope: SearchScope, *, limit: int
    ) -> list[tuple[uuid.UUID, float]]:
        """Keyword matches as ``(id, rank)``."""
        ...

    async def load_children(
        self, ids: Sequence[uuid.UUID], scope: SearchScope
    ) -> dict[uuid.UUID, ChunkRow]:
        """Child chunks by id."""
        ...

    async def load_parent_texts(
        self, ids: Sequence[uuid.UUID], scope: SearchScope
    ) -> dict[uuid.UUID, str]:
        """Parent section texts by id."""
        ...


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


class RetrievalService:
    """Hybrid search for one request. Access control is enforced in the SQL."""

    def __init__(
        self,
        session: AsyncSession,
        embedder: EmbeddingProvider,
        reranker: Reranker | None,
        config: RetrievalConfig,
        tokenizer: Tokenizer | None = None,
        *,
        store: ChunkStore | None = None,
    ) -> None:
        self._repo: ChunkStore = store or ChunkSearchRepository(session)
        self._embedder = embedder
        self._reranker = reranker if config.use_reranker else None
        self._config = config
        self._tokenizer = tokenizer or ApproximateTokenizer()

    async def retrieve(
        self, query: str, scope: SearchScope, *, extra_queries: Sequence[str] = ()
    ) -> RetrievalResult:
        """Find the best sources for ``query``.

        ``extra_queries`` (multi-query expansion) add more ranked lists to the fusion;
        re-ranking always scores against the main query.
        """
        cfg = self._config
        start = time.perf_counter()
        queries = [query, *[q for q in extra_queries if q.strip() and q != query]]
        rankings: list[list[uuid.UUID]] = []
        similarity: dict[uuid.UUID, float] = {}
        for text in queries:
            vector = await self._embedder.embed_query(text)
            dense = await self._repo.dense_search(
                vector,
                scope,
                limit=cfg.candidates,
                ef_search=cfg.ef_search,
                iterative_scan=cfg.iterative_scan,
            )
            rankings.append([chunk_id for chunk_id, _ in dense])
            for chunk_id, sim in dense:
                similarity[chunk_id] = max(sim, similarity.get(chunk_id, -1.0))
            if cfg.use_keyword:
                keyword = await self._repo.keyword_search(
                    keyword_query(text), scope, limit=cfg.candidates
                )
                rankings.append([chunk_id for chunk_id, _ in keyword])

        fused = reciprocal_rank_fusion(rankings, k=cfg.rrf_k)[: cfg.rerank_top_n]
        rows = await self._repo.load_children([chunk_id for chunk_id, _ in fused], scope)
        candidates = [rows[chunk_id] for chunk_id, _ in fused if chunk_id in rows]
        retrieval_ms = _ms(start)

        start = time.perf_counter()
        if self._reranker is not None:
            probabilities = await self._reranker.score(
                query, [RetrievedChunk(row, 0.0).passage for row in candidates]
            )
            scored = [
                RetrievedChunk(row, p) for row, p in zip(candidates, probabilities, strict=True)
            ]
            threshold = cfg.min_score
        else:
            scored = [RetrievedChunk(row, similarity.get(row.id, 0.0)) for row in candidates]
            threshold = cfg.min_similarity
        scored.sort(key=lambda c: c.score, reverse=True)
        rerank_ms = _ms(start)

        top_score = scored[0].score if scored else None
        found = top_score is not None and top_score >= threshold
        selected = select_sources(scored, threshold, cfg) if found else []
        sources = await self._build_sources(selected, scope)
        return RetrievalResult(
            sources=sources,
            candidates=scored,
            top_score=top_score,
            found=found,
            retrieval_ms=retrieval_ms,
            rerank_ms=rerank_ms,
        )

    async def _build_sources(
        self, selected: list[RetrievedChunk], scope: SearchScope
    ) -> list[Source]:
        groups: dict[uuid.UUID, list[RetrievedChunk]] = {}
        for chunk in selected:  # best first, so groups are ordered by their best child
            key = chunk.row.parent_id or chunk.row.id
            groups.setdefault(key, []).append(chunk)
        parent_ids = [chunk.row.parent_id for chunk in selected if chunk.row.parent_id]
        parents = await self._repo.load_parent_texts(parent_ids, scope)

        sources: list[Source] = []
        budget = self._config.max_context_tokens
        for key, chunks in groups.items():
            parent_text = parents.get(key)
            children_text = "\n\n".join(c.row.content for c in chunks)
            context = children_text
            # Tables are already whole; elsewhere prefer the full parent section.
            if (
                parent_text
                and chunks[0].row.chunk_type is not ChunkType.TABLE
                and self._tokenizer.count(parent_text) <= max(budget, 0)
            ):
                context = parent_text
            cost = self._tokenizer.count(context)
            if sources and cost > budget:
                break
            budget -= cost
            first = chunks[0].row
            sources.append(
                Source(
                    index=len(sources) + 1,
                    document_id=first.document_id,
                    document_title=first.document_title,
                    file_type=first.file_type,
                    heading_path=first.heading_path,
                    context=context,
                    chunks=chunks,
                )
            )
        return sources
