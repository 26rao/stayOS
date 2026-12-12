from fastapi.testclient import TestClient

from app.core.config import normalize_database_url, normalize_redis_url
from app.core.connections import DependencyStatus
from app.main import app


def test_health_returns_200() -> None:
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_returns_200_when_dependencies_and_extensions_ready(
    monkeypatch,
) -> None:
    monkeypatch.setattr(
        "app.main.check_dependencies",
        lambda _db, _redis: DependencyStatus(
            postgres_ok=True,
            extensions=["btree_gist", "vector"],
            missing_extensions=[],
            postgres_error=None,
            redis_ok=True,
            redis_error=None,
        ),
    )
    client = TestClient(app)
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "postgres": "ok",
        "extensions": ["btree_gist", "vector"],
        "missing_extensions": [],
        "redis": "ok",
    }


def test_readiness_returns_503_when_extension_missing(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.main.check_dependencies",
        lambda _db, _redis: DependencyStatus(
            postgres_ok=True,
            extensions=["vector"],
            missing_extensions=["btree_gist"],
            postgres_error=None,
            redis_ok=True,
            redis_error=None,
        ),
    )
    client = TestClient(app)
    response = client.get("/health/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["missing_extensions"] == ["btree_gist"]


def test_readiness_returns_503_when_dependencies_unconfigured(monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("REDIS_URL", "")
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        client = TestClient(app)
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json()["status"] == "not_ready"
    finally:
        get_settings.cache_clear()


def test_normalize_database_url_for_supabase_and_local() -> None:
    supabase = normalize_database_url(
        "postgresql://postgres.abc:secret@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
    )
    assert supabase.startswith("postgresql+psycopg://")
    assert "sslmode=require" in supabase

    legacy = normalize_database_url("postgres://u:p@db.abc.supabase.co:5432/postgres")
    assert legacy.startswith("postgresql+psycopg://")
    assert "sslmode=require" in legacy

    local = normalize_database_url("postgresql://stayos:stayos@localhost:5432/stayos")
    assert local == "postgresql+psycopg://stayos:stayos@localhost:5432/stayos"


def test_normalize_redis_url_for_upstash_tls() -> None:
    assert (
        normalize_redis_url("rediss://default:tok@eu1.upstash.io:6379?ssl_cert_reqs=CERT_REQUIRED")
        == "rediss://default:tok@eu1.upstash.io:6379?ssl_cert_reqs=required"
    )
    assert (
        normalize_redis_url("rediss://default:tok@eu1.upstash.io:6379")
        == "rediss://default:tok@eu1.upstash.io:6379"
    )
