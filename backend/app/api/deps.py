"""FastAPI dependencies: settings, DB session, services and the current user."""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated, Literal

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.cookies import ACCESS_COOKIE, CSRF_COOKIE, CSRF_HEADER
from app.core.config import Settings
from app.core.errors import AuthenticationError, CsrfError
from app.core.rates import Rate, parse_rate
from app.core.security import decode_access_token
from app.db.models import User
from app.db.session import Database
from app.services.answer_cache import AnswerCache
from app.services.auth import AuthService, ClientInfo
from app.services.chat import ChatService
from app.services.documents import DocumentService
from app.services.email import EmailSender, build_email_sender
from app.services.embeddings.base import EmbeddingProvider
from app.services.health import HealthService
from app.services.ingestion.queue import IngestionQueue
from app.services.insights import InsightService
from app.services.llm_providers.fallback import FallbackLLM
from app.services.notes import NoteService
from app.services.progress import ProgressBroker, RedisProgressBroker
from app.services.rate_limit import RateLimiter
from app.services.reranker import Reranker
from app.services.speech import Transcriber
from app.services.storage import Storage
from app.services.study import StudyService
from app.services.workspaces import WorkspaceService

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

_bearer = HTTPBearer(auto_error=False, description="Access token (alternative to the cookie)")


def get_settings(request: Request) -> Settings:
    """Settings attached to the app at construction time (swappable in tests)."""
    settings: Settings = request.app.state.settings
    return settings


SettingsDep = Annotated[Settings, Depends(get_settings)]


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """One session per request; services decide when to commit."""
    db: Database = request.app.state.db
    async with db.session() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


def get_email_sender(settings: SettingsDep) -> EmailSender:
    """SMTP when configured, otherwise a logging stand-in."""
    return build_email_sender(settings)


def get_auth_service(
    session: SessionDep,
    settings: SettingsDep,
    email_sender: Annotated[EmailSender, Depends(get_email_sender)],
) -> AuthService:
    """Request-scoped auth service."""
    return AuthService(session, settings, email_sender)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


def get_health_service(request: Request) -> HealthService:
    """Readiness checker over the app's shared clients."""
    return HealthService(request.app.state.db, request.app.state.redis)


HealthServiceDep = Annotated[HealthService, Depends(get_health_service)]


def get_storage(request: Request) -> Storage:
    """Blob storage created at startup."""
    storage: Storage = request.app.state.storage
    return storage


def get_ingestion_queue(request: Request) -> IngestionQueue:
    """Background job queue created at startup."""
    queue: IngestionQueue = request.app.state.ingestion_queue
    return queue


def get_progress_broker(request: Request) -> ProgressBroker:
    """Progress pub/sub over the shared Redis client."""
    return RedisProgressBroker(request.app.state.redis)


ProgressBrokerDep = Annotated[ProgressBroker, Depends(get_progress_broker)]


def get_document_service(
    session: SessionDep,
    settings: SettingsDep,
    storage: Annotated[Storage, Depends(get_storage)],
    queue: Annotated[IngestionQueue, Depends(get_ingestion_queue)],
    broker: ProgressBrokerDep,
) -> DocumentService:
    """Request-scoped document service."""
    return DocumentService(session, settings, storage, queue, broker)


DocumentServiceDep = Annotated[DocumentService, Depends(get_document_service)]


def get_workspace_service(
    session: SessionDep,
    settings: SettingsDep,
    email_sender: Annotated[EmailSender, Depends(get_email_sender)],
) -> WorkspaceService:
    """Request-scoped workspace service."""
    return WorkspaceService(session, settings, email_sender)


WorkspaceServiceDep = Annotated[WorkspaceService, Depends(get_workspace_service)]


def get_llm(request: Request) -> FallbackLLM:
    """The provider chain created at startup."""
    llm: FallbackLLM = request.app.state.llm
    return llm


def get_embedder(request: Request) -> EmbeddingProvider:
    """Query embedder (same model as ingestion), created at startup."""
    embedder: EmbeddingProvider = request.app.state.embedder
    return embedder


def get_reranker(request: Request) -> Reranker | None:
    """Cross-encoder, or None when RERANKER_ENABLED=false."""
    reranker: Reranker | None = request.app.state.reranker
    return reranker


def get_chat_service(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    llm: Annotated[FallbackLLM, Depends(get_llm)],
    embedder: Annotated[EmbeddingProvider, Depends(get_embedder)],
    reranker: Annotated[Reranker | None, Depends(get_reranker)],
) -> ChatService:
    """Request-scoped chat service (answers stream with their own sessions)."""
    cache = None
    if settings.answer_cache_enabled:
        cache = AnswerCache(
            getattr(request.app.state, "redis", None),
            similarity=settings.answer_cache_similarity,
            ttl_seconds=settings.answer_cache_ttl_hours * 3600,
            max_entries=settings.answer_cache_max_entries,
        )
    return ChatService(
        session, settings, request.app.state.db, llm, embedder, reranker, answer_cache=cache
    )


ChatServiceDep = Annotated[ChatService, Depends(get_chat_service)]


def get_insight_service(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    llm: Annotated[FallbackLLM, Depends(get_llm)],
) -> InsightService:
    """Request-scoped insight service."""
    return InsightService(session, settings, request.app.state.db, llm)


InsightServiceDep = Annotated[InsightService, Depends(get_insight_service)]


def get_transcriber(request: Request) -> Transcriber | None:
    """Speech-to-text, or None when SPEECH_ENABLED=false."""
    transcriber: Transcriber | None = request.app.state.transcriber
    return transcriber


TranscriberDep = Annotated[Transcriber | None, Depends(get_transcriber)]


def require_csrf(request: Request) -> None:
    """Double-submit check: the CSRF cookie must match the ``X-CSRF-Token`` header.

    A cross-site attacker can make the browser send cookies but cannot read them,
    so it cannot produce the matching header.
    """
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get(CSRF_HEADER)
    if not cookie or not header or not secrets.compare_digest(cookie, header):
        raise CsrfError


def client_info(request: Request) -> ClientInfo:
    """User agent and client IP (uvicorn ``--proxy-headers`` resolves forwarded IPs)."""
    return ClientInfo(
        user_agent=request.headers.get("user-agent"),
        ip_address=request.client.host if request.client else None,
    )


async def get_current_user(
    request: Request,
    settings: SettingsDep,
    auth_service: AuthServiceDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    """Authenticate with ``Authorization: Bearer`` or the access cookie.

    Cookie-authenticated requests that change state must also pass the CSRF check.
    Bearer requests are exempt: browsers never attach that header on their own.
    """
    if credentials is not None:
        token = credentials.credentials
    else:
        cookie_token = request.cookies.get(ACCESS_COOKIE)
        if not cookie_token:
            raise AuthenticationError
        if request.method not in SAFE_METHODS:
            require_csrf(request)
        token = cookie_token

    claims = decode_access_token(token, settings)
    return await auth_service.get_active_user(claims.subject)


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_rate_limiter(request: Request, settings: SettingsDep) -> RateLimiter:
    """Limiter over the shared Redis client."""
    return RateLimiter(
        getattr(request.app.state, "redis", None), enabled=settings.rate_limit_enabled
    )


RateLimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]
RateBucket = Literal[
    "ask", "upload", "generate", "voice", "invite", "login", "register", "password_reset"
]
_PER_IP: frozenset[str] = frozenset({"login", "register", "password_reset"})


def _rate(settings: Settings, bucket: str) -> Rate:
    value: str = getattr(settings, f"rate_limit_{bucket}")
    return parse_rate(value)


def rate_limit(bucket: RateBucket) -> Callable[..., Awaitable[None]]:
    """Dependency enforcing ``RATE_LIMIT_<BUCKET>``: per user, or per client IP for auth.

    Use as ``dependencies=[Depends(rate_limit("ask"))]``.
    """
    if bucket in _PER_IP:

        async def by_ip(request: Request, settings: SettingsDep, limiter: RateLimiterDep) -> None:
            ip = request.client.host if request.client else "unknown"
            await limiter.hit(
                bucket, f"ip:{ip}", parse_rate(getattr(settings, f"rate_limit_{bucket}"))
            )

        return by_ip

    async def by_user(user: CurrentUser, settings: SettingsDep, limiter: RateLimiterDep) -> None:
        await limiter.hit(
            bucket, f"user:{user.id}", parse_rate(getattr(settings, f"rate_limit_{bucket}"))
        )

    return by_user


def get_note_service(session: SessionDep) -> NoteService:
    """Request-scoped Notes board service."""
    return NoteService(session)


NoteServiceDep = Annotated[NoteService, Depends(get_note_service)]


def get_study_service(
    session: SessionDep, settings: SettingsDep, llm: Annotated[FallbackLLM, Depends(get_llm)]
) -> StudyService:
    """Request-scoped practice tests and progress."""
    return StudyService(session, settings, llm)


StudyServiceDep = Annotated[StudyService, Depends(get_study_service)]
