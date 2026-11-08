"""SQLAlchemy async engine, session factory, and Alembic migration runner."""

import asyncio
import logging
import os
import sys
from collections.abc import AsyncGenerator
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

logger = logging.getLogger(__name__)

engine = create_async_engine(settings.DATABASE_URL, echo=False)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

_ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"


def _alembic_config() -> Config:
    return Config(str(_ALEMBIC_INI))


def _resolved_database_url() -> str:
    """Same precedence as alembic/env.py — tests redirect everything to the test DB."""
    return os.environ.get("TEST_DATABASE_URL") or settings.DATABASE_URL


def _upgrade_head() -> None:
    """Blocking alembic upgrade — runs in a worker thread (no running event loop)."""
    command.upgrade(_alembic_config(), "head")


def _stamp_then_upgrade() -> None:
    """Mark a pre-Alembic database as 0001, then run the rest of the chain.

    Stamping at 0001 (not head) matters: 0002 runs for real afterwards and
    converges the legacy init_db index names on existing environments.
    """
    command.stamp(_alembic_config(), "0001")
    command.upgrade(_alembic_config(), "head")


async def init_db() -> None:
    """Bring the database schema to the current Alembic head.

    All probes and the owner promotion run against the resolved URL — not the
    module engine — so the pytest harness can redirect the whole runner to the
    test database via TEST_DATABASE_URL, exactly like alembic/env.py does.

    Bootstrap for pre-Alembic databases (local dev, homelab dev CT, prod VPS):
    those were fully migrated by the historical init_db() ALTER chain on every
    boot, so the first boot on this code stamps them at 0001 and upgrades.
    The sentinel check requires listings.is_outdated (PLAN-024),
    user_notification_prefs.web_push_enabled (PLAN-027) AND login_events.user_id
    (PLAN-033 — the last object the historical chain created); together they
    prove the chain ran to its final revision. A database without all three
    takes the normal upgrade path, which fails loudly on existing tables
    rather than mis-stamping.
    """
    if os.environ.get("TEST_DATABASE_URL") and "pytest" not in sys.modules:
        from sqlalchemy.engine import make_url

        logger.warning(
            "TEST_DATABASE_URL set outside pytest — migrations will target %s",
            make_url(_resolved_database_url()).render_as_string(hide_password=True),
        )
    probe_engine = create_async_engine(_resolved_database_url())
    try:
        async with probe_engine.connect() as conn:
            has_version_table = bool((
                await conn.execute(text("SELECT to_regclass('alembic_version') IS NOT NULL"))
            ).scalar_one())
            if not has_version_table:
                sentinel_count = (
                    await conn.execute(text(
                        "SELECT COUNT(*) FROM information_schema.columns "
                        "WHERE (table_name = 'listings' AND column_name = 'is_outdated') "
                        "OR (table_name = 'user_notification_prefs' "
                        "AND column_name = 'web_push_enabled') "
                        "OR (table_name = 'login_events' AND column_name = 'user_id')"
                    ))
                ).scalar_one()
                sentinel = sentinel_count == 3

        if has_version_table:
            await asyncio.to_thread(_upgrade_head)
        elif sentinel:
            logger.info(
                "Pre-Alembic database detected — stamping 0001 + upgrade (schema current)"
            )
            await asyncio.to_thread(_stamp_then_upgrade)
        else:
            logger.info("Fresh database — running alembic upgrade head")
            await asyncio.to_thread(_upgrade_head)

        # Boot-time owner promotion — cannot live in the migration chain: the user
        # row is created by the first OAuth login, after any migration has run.
        # No-op afterwards.
        async with probe_engine.begin() as conn:
            await conn.execute(text(
                "UPDATE users SET role = 'admin' "
                "WHERE email = 'marco.roth1983@googlemail.com' AND role = 'member'"
            ))
    finally:
        await probe_engine.dispose()


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency that yields an async database session."""
    async with AsyncSessionLocal() as session:
        yield session
