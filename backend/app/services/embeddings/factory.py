"""Build the configured embedding provider."""

from __future__ import annotations

from typing import Any

from app.core.config import Settings
from app.db.models.document import EMBEDDING_DIM
from app.services.embeddings.base import EmbeddingProvider
from app.services.embeddings.cache import CachedEmbeddingProvider


def build_embedding_provider(settings: Settings, redis_bytes: Any | None) -> EmbeddingProvider:
    """Provider from ``EMBEDDING_PROVIDER``, wrapped in the cache when Redis is given.

    Raises:
        ValueError: if a hosted provider is selected without its API key.
    """
    provider: EmbeddingProvider
    if settings.embedding_provider == "gemini":
        if settings.gemini_api_key is None:
            raise ValueError("EMBEDDING_PROVIDER=gemini requires GEMINI_API_KEY")
        from app.services.embeddings.remote import GeminiEmbeddingProvider

        provider = GeminiEmbeddingProvider(
            settings.gemini_api_key.get_secret_value(),
            settings.gemini_embedding_model,
            dimension=EMBEDDING_DIM,
        )
    elif settings.embedding_provider == "openai":
        if settings.openai_api_key is None:
            raise ValueError("EMBEDDING_PROVIDER=openai requires OPENAI_API_KEY")
        from app.services.embeddings.remote import OpenAIEmbeddingProvider

        provider = OpenAIEmbeddingProvider(
            settings.openai_api_key.get_secret_value(),
            settings.openai_embedding_model,
            dimension=EMBEDDING_DIM,
        )
    else:
        from app.services.embeddings.local import SentenceTransformerProvider

        provider = SentenceTransformerProvider(
            settings.embedding_model,
            device=settings.embedding_device,
            batch_size=settings.embedding_batch_size,
            dimension=EMBEDDING_DIM,
        )

    if redis_bytes is None:
        return provider
    return CachedEmbeddingProvider(
        provider, redis_bytes, ttl_seconds=settings.embedding_cache_ttl_days * 86_400
    )
