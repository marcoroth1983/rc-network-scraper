"""Alembic environment — async engine, URL from app settings.

TEST_DATABASE_URL (set by the pytest harness) redirects all migrations to the
throwaway test database; otherwise app settings.DATABASE_URL is used.
"""
import asyncio
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

config = context.config

if config.config_file_name is not None:
    # disable_existing_loggers MUST stay False: fileConfig's default (True) disables
    # every logger already registered but not listed in alembic.ini — the app's own
    # loggers (app.*, uvicorn.*) exist before migrations run (lifespan/pytest
    # collection) and would be silenced for the rest of the process.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# prepend_sys_path = . in alembic.ini makes `app` importable from /app (container CWD).
from app.models import Base  # noqa: E402

target_metadata = Base.metadata

if os.environ.get("TEST_DATABASE_URL"):
    config.set_main_option("sqlalchemy.url", os.environ["TEST_DATABASE_URL"])
else:
    from app.config import settings  # noqa: E402

    config.set_main_option("sqlalchemy.url", settings.DATABASE_URL)


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
