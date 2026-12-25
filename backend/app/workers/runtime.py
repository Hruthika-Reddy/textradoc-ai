"""Builds the ingestion pipeline with real dependencies for one task run."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache

import httpx
from redis.asyncio import Redis

from app.core.config import Settings
from app.db.session import Database
from app.services.chunking import ChunkingConfig, StructureAwareChunker
from app.services.embeddings.factory import build_embedding_provider
from app.services.ingestion.ocr import OcrEngine, TesseractOcr
from app.services.ingestion.pipeline import IngestionPipeline
from app.services.llm_providers.factory import build_llm
from app.services.llm_providers.fallback import FallbackLLM
from app.services.progress import RedisProgressBroker
from app.services.storage import build_storage
from app.services.tokenization import get_tokenizer


@lru_cache(maxsize=1)
def _tesseract_available() -> bool:
    return TesseractOcr.is_available()


def build_ocr(settings: Settings) -> OcrEngine | None:
    """Tesseract if enabled and installed, else None (scanned pages are then skipped)."""
    if settings.ocr_enabled and _tesseract_available():
        return TesseractOcr(settings.ocr_languages)
    return None


def build_chunker(settings: Settings) -> StructureAwareChunker:
    """Chunker configured from settings, counting tokens with the embedding tokenizer."""
    return StructureAwareChunker(
        get_tokenizer(settings.tokenizer_model),
        ChunkingConfig(
            chunk_size=settings.chunk_size_tokens,
            overlap_ratio=settings.chunk_overlap_ratio,
            parent_max_tokens=settings.parent_max_tokens,
        ),
    )


@asynccontextmanager
async def ingestion_pipeline(settings: Settings) -> AsyncIterator[IngestionPipeline]:
    """A pipeline whose connections live exactly as long as the ``async with`` block.

    Each Celery task runs in its own event loop, so connections are created per run
    (NullPool); the embedding model itself is cached per process.
    """
    database = Database.from_settings(settings, pooled=False)
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    redis_bytes = Redis.from_url(settings.redis_url, decode_responses=False)
    try:
        yield IngestionPipeline(
            database=database,
            storage=build_storage(settings),
            embedder=build_embedding_provider(settings, redis_bytes),
            broker=RedisProgressBroker(redis),
            chunker=build_chunker(settings),
            ocr=build_ocr(settings),
            ocr_dpi=settings.ocr_dpi,
            embed_batch_size=settings.embedding_batch_size,
        )
    finally:
        await redis.aclose()
        await redis_bytes.aclose()
        await database.dispose()


@asynccontextmanager
async def llm_runtime(settings: Settings) -> AsyncIterator[tuple[Database, FallbackLLM]]:
    """A database and LLM chain for one task run (document insights)."""
    database = Database.from_settings(settings, pooled=False)
    http = httpx.AsyncClient(timeout=httpx.Timeout(settings.llm_timeout_seconds, connect=10.0))
    try:
        yield database, build_llm(settings, http)
    finally:
        await http.aclose()
        await database.dispose()
