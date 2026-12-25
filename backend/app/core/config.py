"""Application configuration, loaded from environment variables (and ``.env``)."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Environment = Literal["development", "test", "staging", "production"]

_MIN_SECRET_LENGTH = 32
_INSECURE_SECRET_PREFIXES = ("change-me", "changeme", "secret")


def normalize_database_url(url: str) -> str:
    """Coerce a Postgres URL into the ``postgresql+asyncpg`` form SQLAlchemy expects.

    Managed providers (Neon, Supabase, Render) hand out ``postgres://`` URLs with
    libpq-style query options. asyncpg names ``sslmode`` ``ssl`` and does not
    understand ``channel_binding``, so those are translated or dropped.
    """
    parts = urlsplit(url)
    scheme = "postgresql+asyncpg" if parts.scheme in {"postgres", "postgresql"} else parts.scheme
    query: list[tuple[str, str]] = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        if key == "channel_binding":
            continue
        query.append(("ssl" if key == "sslmode" else key, value))
    return urlunsplit((scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


class Settings(BaseSettings):
    """Typed application settings. Every secret comes from the environment."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- application -------------------------------------------------------
    app_name: str = "TextraDoc AI"
    environment: Environment = "development"
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"
    log_json: bool = True
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]
    frontend_url: str = "http://localhost:5173"

    # --- data stores ---------------------------------------------------------
    database_url: str = "postgresql+asyncpg://documind:documind@localhost:5432/documind"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_echo: bool = False
    redis_url: str = "redis://localhost:6379/0"

    # --- auth ----------------------------------------------------------------
    jwt_secret_key: SecretStr
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    jwt_issuer: str = "documind-api"
    jwt_audience: str = "documind-web"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 14
    password_reset_ttl_minutes: int = 30
    cookie_secure: bool = True
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_domain: str | None = None

    # --- storage & uploads ---------------------------------------------------
    storage_backend: Literal["local", "s3"] = "local"
    storage_local_path: str = "./data/uploads"
    s3_bucket: str | None = None
    s3_endpoint_url: str | None = None  # set for MinIO / R2 / other S3-compatible stores
    s3_region: str | None = None
    s3_access_key_id: SecretStr | None = None
    s3_secret_access_key: SecretStr | None = None
    max_upload_mb: int = 50
    max_files_per_upload: int = 20
    url_fetch_timeout_seconds: float = 20.0
    url_max_bytes: int = 10 * 1024 * 1024

    # --- ingestion -----------------------------------------------------------
    celery_broker_url: str | None = None  # defaults to REDIS_URL
    chunk_size_tokens: int = 500
    chunk_overlap_ratio: float = 0.15
    parent_max_tokens: int = 2000
    ocr_enabled: bool = True
    ocr_languages: str = "eng+hin+tel+kan"  # Tesseract language packs
    ocr_dpi: int = 300
    ingestion_max_retries: int = 3

    # --- embeddings ----------------------------------------------------------
    embedding_provider: Literal["local", "gemini", "openai"] = "local"
    embedding_model: str = "BAAI/bge-m3"
    embedding_batch_size: int = 32
    embedding_device: str = "cpu"
    embedding_cache_ttl_days: int = 30
    tokenizer_model: str = "BAAI/bge-m3"
    gemini_api_key: SecretStr | None = None
    gemini_embedding_model: str = "gemini-embedding-001"
    openai_api_key: SecretStr | None = None
    openai_embedding_model: str = "text-embedding-3-large"

    # --- LLMs (answer generation) ----------------------------------------------
    # Tried in order; the next one is used automatically when a provider fails.
    llm_providers: Annotated[list[Literal["gemini", "openai", "ollama"]], NoDecode] = [
        "gemini",
        "openai",
    ]
    gemini_model: str = "gemini-2.5-flash"
    gemini_thinking_budget: int | None = None  # 0 disables "thinking" on 2.5 Flash
    openai_model: str = "gpt-4o-mini"
    openai_base_url: str = "https://api.openai.com/v1"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 3
    llm_temperature: float = 0.1
    llm_max_output_tokens: int = 1500

    # --- retrieval -------------------------------------------------------------
    retrieval_candidates: int = 30  # per search (dense and keyword)
    rerank_top_n: int = 30  # fused candidates sent to the cross-encoder
    retrieval_top_k: int = 6  # sources given to the LLM (5-8 recommended)
    # Confidence gate on the best re-ranker score. bge-reranker-v2-m3 gives short or broad
    # questions low scores (0.02-0.15) even when the passage answers them, and unrelated
    # ones under 0.001; the answer prompt still says "not found" when sources fall short.
    retrieval_min_score: float = 0.02
    # Once the gate passes, at least this many top passages reach the LLM even if they
    # score low on their own (each part of a multi-part question matches one passage).
    retrieval_min_sources: int = Field(3, ge=1, le=20)
    retrieval_min_similarity: float = 0.45  # gate on cosine similarity if the re-ranker is off
    rrf_k: int = 60
    hnsw_ef_search: int = 100
    hnsw_iterative_scan: bool = True  # pgvector >= 0.8: keep scanning when filters prune
    max_context_tokens: int = 8000
    multi_query_enabled: bool = False
    reranker_enabled: bool = True
    # Load local models in the background when the API starts, so the first question
    # after a restart does not wait ~30-70 s for them.
    preload_models: bool = True
    reranker_model: str = "BAAI/bge-reranker-v2-m3"
    reranker_device: str = "cpu"
    groundedness_check_enabled: bool = True
    chat_history_turns: int = 3

    # --- query router (Phase 5) --------------------------------------------------
    router_enabled: bool = True  # False: every question uses standard RAG
    summary_map_batch_tokens: int = 6000  # map step: tokens of document text per call
    summary_max_batches: int = 12  # longer documents are sampled evenly
    compare_max_documents: int = 4
    compare_chunks_per_document: int = 3
    multi_hop_max_sub_questions: int = 3

    # --- document insights and study aids -------------------------------------------
    insights_auto_generate: bool = True  # summary/topics/entities after ingestion
    insights_max_input_tokens: int = 12000

    # --- voice ---------------------------------------------------------------------
    speech_enabled: bool = True
    whisper_model: str = "small"  # tiny, base, small, medium, large-v3 (multilingual)
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    max_audio_mb: int = 20
    max_audio_seconds: int = 180

    # --- workspaces & collaboration (Phase 6) ----------------------------------------
    invitation_ttl_days: int = Field(default=7, ge=1, le=60)
    max_workspaces_per_user: int = Field(default=20, ge=1)

    # --- outgoing email (invitations, password resets) -------------------------------
    # Email is sent once the host, username and password are all set. Without them the
    # app still works: owners get an invitation link to pass on themselves.
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)  # 465 = TLS from the start
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_from: str | None = None  # default: SMTP_USERNAME

    # --- semantic answer cache -------------------------------------------------------
    # A new question whose embedding is this similar to a recently answered one (same
    # workspace, filters, language and document set) replays the stored answer.
    answer_cache_enabled: bool = True
    answer_cache_similarity: float = Field(default=0.95, gt=0.5, le=1.0)
    answer_cache_ttl_hours: int = Field(default=24, ge=1)
    answer_cache_max_entries: int = Field(default=200, ge=1, le=2000)

    # --- rate limits ("<count>/<second|minute|hour|day>", per user; auth per IP) -------
    rate_limit_enabled: bool = True
    rate_limit_ask: str = "20/minute"
    rate_limit_upload: str = "30/minute"
    rate_limit_generate: str = "10/minute"
    rate_limit_voice: str = "10/minute"
    rate_limit_invite: str = "20/hour"
    rate_limit_login: str = "10/minute"
    rate_limit_register: str = "5/minute"
    rate_limit_password_reset: str = "5/hour"  # noqa: S105 - a rate, not a secret

    @field_validator("cors_origins", "llm_providers", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        """Accept ``A,B`` as well as a JSON list."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator(
        "rate_limit_ask",
        "rate_limit_upload",
        "rate_limit_generate",
        "rate_limit_voice",
        "rate_limit_invite",
        "rate_limit_login",
        "rate_limit_register",
        "rate_limit_password_reset",
    )
    @classmethod
    def _valid_rate(cls, value: str) -> str:
        """Fail at startup on a malformed limit such as ``10/minutes``."""
        from app.core.rates import parse_rate

        parse_rate(value)
        return value

    @field_validator("database_url")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        return normalize_database_url(value)

    @field_validator("jwt_secret_key")
    @classmethod
    def _secret_long_enough(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < _MIN_SECRET_LENGTH:
            raise ValueError(f"JWT_SECRET_KEY must be at least {_MIN_SECRET_LENGTH} characters")
        return value

    @model_validator(mode="after")
    def _production_guards(self) -> Settings:
        if not 0 <= self.chunk_overlap_ratio < 0.5:
            raise ValueError("CHUNK_OVERLAP_RATIO must be in [0, 0.5)")
        if not 1 <= self.retrieval_top_k <= self.rerank_top_n <= self.retrieval_candidates * 2:
            raise ValueError("need 1 <= RETRIEVAL_TOP_K <= RERANK_TOP_N <= 2 * CANDIDATES")
        if not 1 <= self.compare_max_documents <= 8:
            raise ValueError("COMPARE_MAX_DOCUMENTS must be between 1 and 8")
        if not self.llm_providers:
            raise ValueError("LLM_PROVIDERS must name at least one provider")
        if self.storage_backend == "s3" and not self.s3_bucket:
            raise ValueError("STORAGE_BACKEND=s3 requires S3_BUCKET")
        if self.cookie_samesite == "none" and not self.cookie_secure:
            raise ValueError("COOKIE_SAMESITE=none requires COOKIE_SECURE=true")
        if self.is_production:
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
            secret = self.jwt_secret_key.get_secret_value().lower()
            if secret.startswith(_INSECURE_SECRET_PREFIXES):
                raise ValueError("JWT_SECRET_KEY still holds a placeholder value")
        return self

    @property
    def smtp_configured(self) -> bool:
        """True when invitations and password resets can really be emailed."""
        password = self.smtp_password.get_secret_value() if self.smtp_password else ""
        return bool(self.smtp_host and self.smtp_username and password)

    @property
    def is_production(self) -> bool:
        """True when running in the production environment."""
        return self.environment == "production"

    @property
    def max_upload_bytes(self) -> int:
        """Per-file upload limit in bytes."""
        return self.max_upload_mb * 1024 * 1024

    @property
    def broker_url(self) -> str:
        """Celery broker (Redis unless overridden)."""
        return self.celery_broker_url or self.redis_url

    @property
    def refresh_cookie_path(self) -> str:
        """Scope the refresh cookie to auth routes so it is not sent on every request."""
        return f"{self.api_v1_prefix}/auth"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings instance (read once from the environment)."""
    return Settings()  # required fields (JWT_SECRET_KEY) come from the environment
