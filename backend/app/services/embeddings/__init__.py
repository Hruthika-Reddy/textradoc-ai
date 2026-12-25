"""Pluggable text embeddings."""

from app.services.embeddings.base import EmbeddingError, EmbeddingProvider

__all__ = ["EmbeddingError", "EmbeddingProvider"]
