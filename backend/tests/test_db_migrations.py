"""Guard: ORM models and the Alembic chain must not drift.

Replaces the PLAN-031 init_db() ALTER guard. The conftest session fixture builds
the test schema via `alembic upgrade head`; this test then compares the migrated
schema against Base.metadata. A column added to a model without a migration fails
here — the same drift class that 500'd prod saved_searches in PLAN-031.
"""
import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from app.models import Base

pytestmark = pytest.mark.integration

# Objects the baseline manages by hand — no SQLAlchemy model exists for them
# (tables incl. their indexes are excluded via the table filter; the index on
# the ORM table user_favorites and its three snapshot columns need explicit
# entries). Exactly these are excluded — anything else that drifts trips the guard.
_HAND_MANAGED_TABLES = {"llm_models", "user_notification_prefs"}
_HAND_MANAGED_COLUMNS = {
    ("user_favorites", "last_known_is_sold"),
    ("user_favorites", "last_known_price_numeric"),
    ("user_favorites", "last_known_scraped_at"),
}
_HAND_MANAGED_INDEXES = {"ix_user_favorites_user_id"}


def _include_object(obj, name, type_, reflected, compare_to):
    if type_ == "table" and name in _HAND_MANAGED_TABLES:
        return False
    if type_ == "column" and (obj.table.name, name) in _HAND_MANAGED_COLUMNS:
        return False
    if type_ == "index" and name in _HAND_MANAGED_INDEXES:
        return False
    return True


@pytest.mark.asyncio
async def test_upgrade_head_leaves_no_model_drift(test_engine):
    def _diff(sync_conn):
        ctx = MigrationContext.configure(
            sync_conn,
            opts={"compare_type": True, "include_object": _include_object},
        )
        return compare_metadata(ctx, Base.metadata)

    async with test_engine.connect() as conn:
        diffs = await conn.run_sync(_diff)

    assert diffs == [], f"Schema drift between models and migrations: {diffs}"
