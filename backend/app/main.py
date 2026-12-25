"""Application factory.

Run with ``uvicorn app.main:create_app --factory``.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from redis.asyncio import Redis

from app import __version__
from app.api.cookies import CSRF_HEADER
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import REQUEST_ID_HEADER, RequestContextMiddleware
from app.db.session import Database
from app.services.embeddings.factory import build_embedding_provider
from app.services.ingestion.queue import CeleryIngestionQueue
from app.services.llm_providers.factory import build_llm
from app.services.reranker import CrossEncoderReranker
from app.services.speech import FasterWhisperTranscriber
from app.services.storage import build_storage

logger = logging.getLogger(__name__)


async def preload_models(*models: object) -> None:
    """Load local models in the background (anything with a ``warm_up`` method).

    Requests are served meanwhile; one that needs a model still loading simply waits
    for it, as it would have without preloading. Failures are logged, never raised.
    """
    for model in models:
        warm_up = getattr(model, "warm_up", None)
        if warm_up is None:
            continue
        started = asyncio.get_running_loop().time()
        try:
            await warm_up()
        except Exception:
            logger.warning("model preload failed", exc_info=True)
            continue
        logger.info(
            "model preloaded",
            extra={
                "model": getattr(model, "name", type(model).__name__),
                "seconds": round(asyncio.get_running_loop().time() - started, 1),
            },
        )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Open shared clients on startup; close them on shutdown."""
    settings: Settings = app.state.settings
    app.state.db = Database.from_settings(settings)
    app.state.redis = Redis.from_url(settings.redis_url, decode_responses=True)
    # Tests may pre-install fakes; only build the real ones when absent.
    if getattr(app.state, "storage", None) is None:
        app.state.storage = build_storage(settings)
    if getattr(app.state, "ingestion_queue", None) is None:
        app.state.ingestion_queue = CeleryIngestionQueue()
    if not hasattr(app.state, "transcriber"):
        # The Whisper model itself loads on the first voice request.
        app.state.transcriber = (
            FasterWhisperTranscriber(
                settings.whisper_model,
                device=settings.whisper_device,
                compute_type=settings.whisper_compute_type,
                max_seconds=settings.max_audio_seconds,
            )
            if settings.speech_enabled
            else None
        )
    # Embedding cache: binary values, so a second client without decode_responses.
    app.state.redis_bytes = Redis.from_url(settings.redis_url, decode_responses=False)
    app.state.http = httpx.AsyncClient(
        timeout=httpx.Timeout(settings.llm_timeout_seconds, connect=10.0)
    )
    if getattr(app.state, "llm", None) is None:
        app.state.llm = build_llm(settings, app.state.http)
    if getattr(app.state, "embedder", None) is None:
        # Models load lazily on first use (bge-m3 and the re-ranker take ~1 min on CPU).
        app.state.embedder = build_embedding_provider(settings, app.state.redis_bytes)
    if not hasattr(app.state, "reranker"):
        app.state.reranker = (
            CrossEncoderReranker(settings.reranker_model, device=settings.reranker_device)
            if settings.reranker_enabled
            else None
        )
    logger.info("application started", extra={"environment": settings.environment})
    preload = (
        asyncio.create_task(preload_models(app.state.embedder, app.state.reranker))
        if settings.preload_models
        else None
    )
    try:
        yield
    finally:
        if preload is not None and not preload.done():
            preload.cancel()
        await app.state.http.aclose()
        await app.state.redis_bytes.aclose()
        await app.state.redis.aclose()
        await app.state.db.dispose()
        logger.info("application stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI application. Pass ``settings`` to override the environment."""
    settings = settings or get_settings()
    configure_logging(settings.log_level, json_logs=settings.log_json)

    prefix = settings.api_v1_prefix
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        summary="Document intelligence with grounded, cited answers (RAG).",
        openapi_url=f"{prefix}/openapi.json",
        docs_url=f"{prefix}/docs",
        redoc_url=f"{prefix}/redoc",
        lifespan=lifespan,
    )
    app.state.settings = settings

    # add_middleware prepends, so the last one added is outermost: request ids
    # wrap everything, including CORS preflight responses.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", CSRF_HEADER, REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
    )
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)
    app.include_router(api_router, prefix=prefix)
    return app
