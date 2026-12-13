from logging.config import fileConfig
import os

from alembic import context

from app.core.config import get_settings, normalize_database_url
from app.core.connections import build_db_engine
from app.db import models as _all_models  # noqa: F401
from app.db.base import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _resolve_database_url() -> str:
    # Prefer programmatic override (avoids ConfigParser '%' interpolation issues with encoded passwords).
    attr_url = config.attributes.get("database_url")
    if attr_url:
        return normalize_database_url(str(attr_url))

    env_override = os.getenv("ALEMBIC_DATABASE_URL")
    if env_override:
        return normalize_database_url(env_override)

    ini_url = config.get_main_option("sqlalchemy.url")
    if ini_url:
        return normalize_database_url(ini_url)

    settings = get_settings()
    if not settings.normalized_database_url:
        raise RuntimeError("DATABASE_URL is not configured for Alembic")
    return settings.normalized_database_url


def run_migrations_offline() -> None:
    url = _resolve_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = build_db_engine(_resolve_database_url(), pool_size=1, max_overflow=0)
    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
                transaction_per_migration=True,
            )

            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
