from __future__ import annotations

import asyncio
from collections.abc import MutableMapping
from logging.config import fileConfig
from typing import Any, Literal

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context
from app.core.config import clean_database_url, get_settings
from app.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

NameType = Literal["schema", "table", "column", "index", "unique_constraint", "foreign_key_constraint"]


def _resolve_migration_connection() -> tuple[str, dict[str, Any]]:
    """Resolve direct Postgres asyncpg URL and connect_args without mutating global config."""
    settings = get_settings()
    raw_direct = settings.direct_url.strip()
    if raw_direct:
        return clean_database_url(raw_direct)
    if settings.database_url:
        return settings.database_url, dict(settings.database_connect_args)
    configured = (config.get_main_option("sqlalchemy.url") or "").strip()
    if configured:
        return clean_database_url(configured)
    raise RuntimeError("DIRECT_URL or DATABASE_URL must be configured for Alembic")


def include_name(
    name: str | None,
    type_: NameType,
    parent_names: MutableMapping[Literal["schema_name", "table_name", "schema_qualified_table_name"], str | None],
) -> bool:
    """Restrict autogenerate/check inspection to public schema domain tables (exclude Prisma ledger)."""
    if type_ == "schema":
        return name in (None, "public")
    if type_ == "table":
        if parent_names.get("schema_name") not in (None, "public"):
            return False
        if name == "_prisma_migrations":
            return False
    return True


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url, _ = _resolve_migration_connection()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_schemas=False,
        include_name=include_name,
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Configure Alembic context with an active synchronous connection."""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_schemas=False,
        include_name=include_name,
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Create an async NullPool engine and execute migrations."""
    url, connect_args = _resolve_migration_connection()
    connectable = create_async_engine(
        url,
        connect_args=connect_args,
        poolclass=pool.NullPool,
    )

    try:
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
