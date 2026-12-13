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
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    frontend_base_url: str = Field(default="http://localhost:3000")
    supabase_url: str = Field(default="")
    supabase_jwks_url: str = Field(default="")
    supabase_jwt_issuer: str = Field(default="")
    supabase_jwt_audience: str = Field(default="authenticated")
    supabase_jwt_secret: str = Field(default="")
    razorpay_webhook_secret: str = Field(default="")
    rag_provider: str = Field(default="fake")
    rag_api_base_url: str = Field(default="https://api.openai.com/v1")
    rag_api_key: str = Field(default="")
    rag_embedding_model: str = Field(default="text-embedding-3-small")
    rag_chat_model: str = Field(default="gpt-4o-mini")
    rag_embedding_dim: int = Field(default=384, ge=64, le=3072)
    rag_chunk_target_tokens: int = Field(default=400, ge=50, le=2000)
    rag_chunk_overlap_tokens: int = Field(default=60, ge=0, le=500)
    rag_max_upload_bytes: int = Field(default=5 * 1024 * 1024, ge=1024)
    agent_provider: str = Field(default="fake")
    agent_max_tool_calls: int = Field(default=8, ge=1, le=20)
    agent_timeout_seconds: float = Field(default=15.0, gt=0.0, le=120.0)
    rate_limit_enabled: bool = Field(default=True)
    rate_limit_public_per_minute: int = Field(default=60, ge=1, le=10000)
    rate_limit_auth_per_minute: int = Field(default=20, ge=1, le=10000)
    rate_limit_ai_per_minute: int = Field(default=20, ge=1, le=10000)
    max_request_body_bytes: int = Field(default=6 * 1024 * 1024, ge=1024)

    @property
    def effective_cors_origins(self) -> list[str]:
        return [
            o.strip().rstrip("/")
            for o in self.cors_origins
            if o.strip() and o.strip() != "*"
        ]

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
        cors_origins=origins,
        frontend_base_url=os.getenv("FRONTEND_BASE_URL", "http://localhost:3000").strip().rstrip("/"),
        supabase_url=os.getenv("SUPABASE_URL", ""),
        supabase_jwks_url=os.getenv("SUPABASE_JWKS_URL", ""),
        supabase_jwt_issuer=os.getenv("SUPABASE_JWT_ISSUER", ""),
        supabase_jwt_audience=os.getenv("SUPABASE_JWT_AUDIENCE", "authenticated"),
        supabase_jwt_secret=os.getenv("SUPABASE_JWT_SECRET", ""),
        razorpay_webhook_secret=os.getenv("RAZORPAY_WEBHOOK_SECRET", ""),
        rag_provider=os.getenv("RAG_PROVIDER", "fake").strip().lower(),
        rag_api_base_url=os.getenv("RAG_API_BASE_URL", "https://api.openai.com/v1").strip().rstrip("/"),
        rag_api_key=os.getenv("RAG_API_KEY", "").strip(),
        rag_embedding_model=os.getenv("RAG_EMBEDDING_MODEL", "text-embedding-3-small").strip(),
        rag_chat_model=os.getenv("RAG_CHAT_MODEL", "gpt-4o-mini").strip(),
        rag_embedding_dim=int(os.getenv("RAG_EMBEDDING_DIM", "384")),
        rag_chunk_target_tokens=int(os.getenv("RAG_CHUNK_TARGET_TOKENS", "400")),
        rag_chunk_overlap_tokens=int(os.getenv("RAG_CHUNK_OVERLAP_TOKENS", "60")),
        rag_max_upload_bytes=int(os.getenv("RAG_MAX_UPLOAD_BYTES", str(5 * 1024 * 1024))),
        agent_provider=os.getenv("AGENT_PROVIDER", os.getenv("RAG_PROVIDER", "fake")).strip().lower(),
        agent_max_tool_calls=int(os.getenv("AGENT_MAX_TOOL_CALLS", "8")),
        agent_timeout_seconds=float(os.getenv("AGENT_TIMEOUT_SECONDS", "15.0")),
        rate_limit_enabled=os.getenv("RATE_LIMIT_ENABLED", "true").strip().lower() == "true",
        rate_limit_public_per_minute=int(os.getenv("RATE_LIMIT_PUBLIC_PER_MINUTE", "60")),
        rate_limit_auth_per_minute=int(os.getenv("RATE_LIMIT_AUTH_PER_MINUTE", "20")),
        rate_limit_ai_per_minute=int(os.getenv("RATE_LIMIT_AI_PER_MINUTE", "20")),
        max_request_body_bytes=int(os.getenv("MAX_REQUEST_BODY_BYTES", str(6 * 1024 * 1024))),
    )
