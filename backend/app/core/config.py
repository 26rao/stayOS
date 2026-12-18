import os
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from dotenv import load_dotenv
from pydantic import BaseModel, Field

# Load root .env if present (does not override real process environment variables).
_REPO_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(_REPO_ROOT / ".env", override=False)

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def normalize_database_url(raw_url: str) -> str:
    """Normalize PostgreSQL URLs for SQLAlchemy + psycopg3 and enforce SSL for remote hosts."""
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]

    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if host and host not in _LOCAL_HOSTS and "sslmode" not in query:
        query["sslmode"] = "require"
    return urlunparse(parsed._replace(query=urlencode(query)))


def normalize_redis_url(raw_url: str) -> str:
    """Normalize Redis URLs, keeping TLS certificate verification compatible with redis-py."""
    url = raw_url.strip()
    parsed = urlparse(url)
    if parsed.scheme == "rediss":
        query = dict(parse_qsl(parsed.query, keep_blank_values=True))
        if query.get("ssl_cert_reqs") == "CERT_REQUIRED":
            query["ssl_cert_reqs"] = "required"
            return urlunparse(parsed._replace(query=urlencode(query)))
    return url


class Settings(BaseModel):
    app_env: str = Field(default="development")
    log_level: str = Field(default="INFO")
    database_url: str = Field(default="")
    test_database_url: str = Field(default="")
    redis_url: str = Field(default="")
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=5, ge=0, le=50)
    outbox_inline_publish: bool = Field(default=False)
    automation_scheduler: str = Field(default="celery")
    backend_public_url: str = Field(default="")
    qstash_url: str = Field(default="https://qstash.upstash.io")
    qstash_token: str = Field(default="")
    qstash_current_signing_key: str = Field(default="")
    qstash_next_signing_key: str = Field(default="")
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    frontend_base_url: str = Field(default="http://localhost:3000")
    cookie_samesite: str = Field(default="auto")
    supabase_url: str = Field(default="")
    supabase_jwks_url: str = Field(default="")
    supabase_jwt_issuer: str = Field(default="")
    supabase_jwt_audience: str = Field(default="authenticated")
    supabase_jwt_secret: str = Field(default="")
    razorpay_webhook_secret: str = Field(default="")
    rag_provider: str = Field(default="fake")
    rag_embedding_provider: str = Field(default="auto")
    rag_api_base_url: str = Field(default="https://api.openai.com/v1")
    rag_api_key: str = Field(default="")
    llm_api_key: str = Field(default="")
    rag_embedding_model: str = Field(default="")
    rag_chat_model: str = Field(default="")
    rag_embedding_dim: int = Field(default=384, ge=64, le=3072)
    rag_chunk_target_tokens: int = Field(default=400, ge=50, le=2000)
    rag_chunk_overlap_tokens: int = Field(default=60, ge=0, le=500)
    rag_max_upload_bytes: int = Field(default=5 * 1024 * 1024, ge=1024)
    agent_provider: str = Field(default="fake")
    agent_max_tool_calls: int = Field(default=8, ge=1, le=20)
    agent_timeout_seconds: float = Field(default=30.0, gt=0.0, le=120.0)
    llm_max_completion_tokens: int = Field(default=640, ge=64, le=4096)
    llm_reasoning_effort: str = Field(default="low")
    llm_request_timeout_seconds: float = Field(default=15.0, gt=0.0, le=60.0)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_backoff_base_seconds: float = Field(default=2.0, ge=0.1, le=30.0)
    llm_max_retry_wait_seconds: float = Field(default=20.0, ge=0.5, le=120.0)
    llm_min_request_interval_seconds: float = Field(default=0.75, ge=0.0, le=30.0)
    llm_session_request_budget: int = Field(default=250, ge=1, le=10000)
    llm_session_token_budget: int = Field(default=150000, ge=1000, le=5000000)
    rate_limit_enabled: bool = Field(default=True)
    booking_flexible_days: int = Field(default=7, ge=0, le=14)
    rate_limit_public_per_minute: int = Field(default=60, ge=1, le=10000)
    rate_limit_auth_per_minute: int = Field(default=20, ge=1, le=10000)
    rate_limit_ai_per_minute: int = Field(default=20, ge=1, le=10000)
    max_request_body_bytes: int = Field(default=6 * 1024 * 1024, ge=1024)

    @property
    def effective_cors_origins(self) -> list[str]:
        origins: list[str] = []
        for raw in self.cors_origins:
            cleaned = raw.strip().rstrip("/")
            if cleaned and cleaned != "*" and cleaned not in origins:
                origins.append(cleaned)
        fb = self.frontend_base_url.strip().rstrip("/")
        if fb and fb != "*" and fb.startswith(("http://", "https://")) and fb not in origins:
            # Keep default localhost fallback out unless explicitly configured as frontend_base_url or cors_origins
            if origins == [] or fb != "http://localhost:3000":
                origins.append(fb)
        return origins

    @property
    def effective_cookie_samesite(self) -> str:
        raw = self.cookie_samesite.strip().lower()
        if raw in ("lax", "none", "strict"):
            return raw
        if self.frontend_base_url.strip().lower().startswith("https://") or any(
            o.lower().startswith("https://") for o in self.effective_cors_origins
        ):
            return "none"
        return "lax"

    @property
    def effective_cookie_secure(self) -> bool:
        return (
            self.app_env.strip().lower() == "production"
            or self.effective_cookie_samesite == "none"
        )

    @property
    def effective_supabase_jwks_url(self) -> str:
        if self.supabase_jwks_url:
            return self.supabase_jwks_url.strip()
        base = self.supabase_url.strip().rstrip("/")
        return f"{base}/auth/v1/.well-known/jwks.json" if base else ""

    @property
    def effective_supabase_jwt_issuer(self) -> str:
        if self.supabase_jwt_issuer:
            return self.supabase_jwt_issuer.strip()
        base = self.supabase_url.strip().rstrip("/")
        return f"{base}/auth/v1" if base else ""

    @property
    def effective_llm_api_key(self) -> str:
        return self.llm_api_key.strip() or self.rag_api_key.strip()

    @property
    def effective_llm_base_url(self) -> str:
        base = self.rag_api_base_url.strip().rstrip("/")
        if (self.rag_provider == "groq" or self.agent_provider == "groq") and (
            not base or base == "https://api.openai.com/v1"
        ):
            return "https://api.groq.com/openai/v1"
        return base or "https://api.openai.com/v1"

    @property
    def effective_llm_model(self) -> str:
        if self.rag_chat_model.strip():
            return self.rag_chat_model.strip()
        if self.rag_provider == "groq" or self.agent_provider == "groq":
            return "openai/gpt-oss-120b"
        return "gpt-4o-mini"

    @property
    def effective_embedding_provider(self) -> str:
        explicit = self.rag_embedding_provider.strip().lower()
        if explicit and explicit != "auto":
            return explicit
        if self.rag_provider == "groq":
            return "fastembed"
        if self.rag_provider == "openai_compatible":
            return "openai_compatible"
        return "fake"

    @property
    def effective_embedding_model(self) -> str:
        if self.rag_embedding_model.strip():
            return self.rag_embedding_model.strip()
        emb_provider = self.effective_embedding_provider
        if emb_provider in ("fastembed", "sentence_transformers"):
            return "sentence-transformers/all-MiniLM-L6-v2"
        if emb_provider == "openai_compatible":
            return "text-embedding-3-small"
        return "fake-hash-rag-v1"

    @property
    def normalized_database_url(self) -> str:
        return normalize_database_url(self.database_url) if self.database_url else ""

    @property
    def normalized_test_database_url(self) -> str:
        return (
            normalize_database_url(self.test_database_url)
            if self.test_database_url
            else ""
        )

    @property
    def normalized_redis_url(self) -> str:
        return normalize_redis_url(self.redis_url) if self.redis_url else ""


@lru_cache
def get_settings() -> Settings:
    raw_origins = os.getenv("CORS_ORIGINS", "http://localhost:3000")
    origins = [o.strip() for o in raw_origins.split(",") if o.strip()]
    return Settings(
        app_env=os.getenv("APP_ENV", "development"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        database_url=os.getenv("DATABASE_URL", ""),
        test_database_url=os.getenv("TEST_DATABASE_URL", ""),
        redis_url=os.getenv("REDIS_URL", ""),
        db_pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
        db_max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "5")),
        outbox_inline_publish=os.getenv("OUTBOX_INLINE_PUBLISH", "false").strip().lower() == "true",
        automation_scheduler=os.getenv("AUTOMATION_SCHEDULER", "celery").strip().lower(),
        backend_public_url=os.getenv("BACKEND_PUBLIC_URL", "").strip().rstrip("/"),
        qstash_url=os.getenv("QSTASH_URL", "https://qstash.upstash.io").strip().rstrip("/"),
        qstash_token=os.getenv("QSTASH_TOKEN", "").strip(),
        qstash_current_signing_key=os.getenv("QSTASH_CURRENT_SIGNING_KEY", "").strip(),
        qstash_next_signing_key=os.getenv("QSTASH_NEXT_SIGNING_KEY", "").strip(),
        cors_origins=origins,
        frontend_base_url=os.getenv("FRONTEND_BASE_URL", "http://localhost:3000").strip().rstrip("/"),
        cookie_samesite=os.getenv("COOKIE_SAMESITE", "auto").strip().lower(),
        supabase_url=os.getenv("SUPABASE_URL", ""),
        supabase_jwks_url=os.getenv("SUPABASE_JWKS_URL", ""),
        supabase_jwt_issuer=os.getenv("SUPABASE_JWT_ISSUER", ""),
        supabase_jwt_audience=os.getenv("SUPABASE_JWT_AUDIENCE", "authenticated"),
        supabase_jwt_secret=os.getenv("SUPABASE_JWT_SECRET", ""),
        razorpay_webhook_secret=os.getenv("RAZORPAY_WEBHOOK_SECRET", ""),
        rag_provider=os.getenv("RAG_PROVIDER", "fake").strip().lower(),
        rag_embedding_provider=os.getenv("RAG_EMBEDDING_PROVIDER", "auto").strip().lower(),
        rag_api_base_url=os.getenv("RAG_API_BASE_URL", os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")).strip().rstrip("/"),
        rag_api_key=os.getenv("RAG_API_KEY", "").strip(),
        llm_api_key=(os.getenv("LLM_API") or os.getenv("LLM_API_KEY") or "").strip(),
        rag_embedding_model=os.getenv("RAG_EMBEDDING_MODEL", "").strip(),
        rag_chat_model=(os.getenv("RAG_CHAT_MODEL") or os.getenv("LLM_MODEL") or "").strip(),
        rag_embedding_dim=int(os.getenv("RAG_EMBEDDING_DIM", "384")),
        rag_chunk_target_tokens=int(os.getenv("RAG_CHUNK_TARGET_TOKENS", "400")),
        rag_chunk_overlap_tokens=int(os.getenv("RAG_CHUNK_OVERLAP_TOKENS", "60")),
        rag_max_upload_bytes=int(os.getenv("RAG_MAX_UPLOAD_BYTES", str(5 * 1024 * 1024))),
        agent_provider=os.getenv("AGENT_PROVIDER", os.getenv("RAG_PROVIDER", "fake")).strip().lower(),
        agent_max_tool_calls=int(os.getenv("AGENT_MAX_TOOL_CALLS", "8")),
        agent_timeout_seconds=float(os.getenv("AGENT_TIMEOUT_SECONDS", "30.0")),
        llm_max_completion_tokens=int(os.getenv("LLM_MAX_COMPLETION_TOKENS", "640")),
        llm_reasoning_effort=os.getenv("LLM_REASONING_EFFORT", "low").strip().lower(),
        llm_request_timeout_seconds=float(os.getenv("LLM_REQUEST_TIMEOUT_SECONDS", "15.0")),
        llm_max_retries=int(os.getenv("LLM_MAX_RETRIES", "2")),
        llm_backoff_base_seconds=float(os.getenv("LLM_BACKOFF_BASE_SECONDS", "2.0")),
        llm_max_retry_wait_seconds=float(os.getenv("LLM_MAX_RETRY_WAIT_SECONDS", "20.0")),
        llm_min_request_interval_seconds=float(os.getenv("LLM_MIN_REQUEST_INTERVAL_SECONDS", "0.75")),
        llm_session_request_budget=int(os.getenv("LLM_SESSION_REQUEST_BUDGET", "250")),
        llm_session_token_budget=int(os.getenv("LLM_SESSION_TOKEN_BUDGET", "150000")),
        rate_limit_enabled=os.getenv("RATE_LIMIT_ENABLED", "true").strip().lower() == "true",
        booking_flexible_days=int(os.getenv("BOOKING_FLEXIBLE_DAYS", "7")),
        rate_limit_public_per_minute=int(os.getenv("RATE_LIMIT_PUBLIC_PER_MINUTE", "60")),
        rate_limit_auth_per_minute=int(os.getenv("RATE_LIMIT_AUTH_PER_MINUTE", "20")),
        rate_limit_ai_per_minute=int(os.getenv("RATE_LIMIT_AI_PER_MINUTE", "20")),
        max_request_body_bytes=int(os.getenv("MAX_REQUEST_BODY_BYTES", str(6 * 1024 * 1024))),
    )
