from dataclasses import dataclass

import redis
from sqlalchemy import Engine, create_engine, text

REQUIRED_POSTGRES_EXTENSIONS = ("btree_gist", "vector")


@dataclass(frozen=True)
class DependencyStatus:
    postgres_ok: bool
    extensions: list[str]
    missing_extensions: list[str]
    postgres_error: str | None
    redis_ok: bool
    redis_error: str | None

    @property
    def ready(self) -> bool:
        return self.postgres_ok and not self.missing_extensions and self.redis_ok


def build_db_engine(
    database_url: str,
    *,
    pool_size: int = 5,
    max_overflow: int = 5,
) -> Engine:
    """Create a synchronous SQLAlchemy 2 engine tuned for cloud-hosted Postgres poolers."""
    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_recycle=120,
        pool_size=pool_size,
        max_overflow=max_overflow,
        connect_args={
            "connect_timeout": 15,
            "keepalives": 1,
            "keepalives_idle": 30,
            "keepalives_interval": 10,
            "keepalives_count": 5,
        },
    )


def build_redis_client(redis_url: str) -> redis.Redis:
    """Create a Redis client supporting both redis:// and TLS rediss:// (Upstash)."""
    return redis.from_url(
        redis_url,
        socket_connect_timeout=5,
        socket_timeout=5,
        decode_responses=True,
    )


def check_postgres_ready(database_url: str) -> tuple[bool, list[str], str | None]:
    """Verify PostgreSQL connectivity and required extensions without exposing credentials."""
    if not database_url:
        return False, [], "DATABASE_URL is not configured"

    engine: Engine | None = None
    try:
        engine = build_db_engine(database_url, pool_size=1, max_overflow=0)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            rows = conn.execute(
                text(
                    "SELECT extname FROM pg_extension "
                    "WHERE extname IN ('vector', 'btree_gist') "
                    "ORDER BY extname"
                )
            )
            extensions = [row[0] for row in rows]
        return True, extensions, None
    except Exception as exc:  # noqa: BLE001 - return safe error type for readiness
        return False, [], type(exc).__name__
    finally:
        if engine is not None:
            engine.dispose()


def check_redis_ready(redis_url: str) -> tuple[bool, str | None]:
    """Verify Redis connectivity (including TLS for Upstash) without exposing credentials."""
    if not redis_url:
        return False, "REDIS_URL is not configured"

    client: redis.Redis | None = None
    try:
        client = build_redis_client(redis_url)
        ok = bool(client.ping())
        return ok, None if ok else "PING returned falsy"
    except Exception as exc:  # noqa: BLE001 - return safe error type for readiness
        return False, type(exc).__name__
    finally:
        if client is not None:
            client.close()


def check_dependencies(database_url: str, redis_url: str) -> DependencyStatus:
    pg_ok, extensions, pg_err = check_postgres_ready(database_url)
    missing = [ext for ext in REQUIRED_POSTGRES_EXTENSIONS if ext not in extensions]
    redis_ok, redis_err = check_redis_ready(redis_url)
    return DependencyStatus(
        postgres_ok=pg_ok,
        extensions=extensions,
        missing_extensions=missing,
        postgres_error=pg_err,
        redis_ok=redis_ok,
        redis_error=redis_err,
    )
