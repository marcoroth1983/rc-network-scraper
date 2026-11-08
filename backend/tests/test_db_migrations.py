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
from sqlalchemy import inspect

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

# The hand-managed raw-SQL tables are invisible to compare_metadata (table-level
# filter above) — their exact structure (columns, types, indexes, prefs FK) is
# asserted directly by test_raw_sql_tables_structure instead.
_RAW_SQL_TABLE_COLUMNS = {
    "llm_models": {
        "model_id",
        "position",
        "context_length",
        "created_upstream",
        "added_at",
        "last_refresh_at",
        "consecutive_failures",
        "disabled_until",
        "last_error",
        "is_active",
    },
    "user_notification_prefs": {
        "user_id",
        "new_search_results",
        "fav_sold",
        "fav_price",
        "fav_deleted",
        "web_push_enabled",
        "updated_at",
    },
}

_TS = "TIMESTAMP"  # SQLAlchemy str() repr of DateTime(timezone=True) under the asyncpg dialect
_RAW_SQL_TABLE_TYPES = {
    "llm_models": {
        "model_id": "TEXT",
        "position": "INTEGER",
        "context_length": "INTEGER",
        "created_upstream": _TS,
        "added_at": _TS,
        "last_refresh_at": _TS,
        "consecutive_failures": "INTEGER",
        "disabled_until": _TS,
        "last_error": "TEXT",
        "is_active": "BOOLEAN",
    },
    "user_notification_prefs": {
        "user_id": "INTEGER",
        "new_search_results": "BOOLEAN",
        "fav_sold": "BOOLEAN",
        "fav_price": "BOOLEAN",
        "fav_deleted": "BOOLEAN",
        "web_push_enabled": "BOOLEAN",
        "updated_at": _TS,
    },
}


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


@pytest.mark.asyncio
async def test_raw_sql_tables_structure(test_engine):
    """Structural assertions for the hand-managed raw-SQL tables.

    The table-level exclusion in _include_object makes llm_models and
    user_notification_prefs invisible to compare_metadata — regressions to
    their column names, column types, indexes or the prefs FK would otherwise
    stay green here (e.g. llm_models.is_active, read by model_cascade on every
    cascade load, or the DSGVO-relevant prefs ON DELETE CASCADE).
    """

    def _structure(sync_conn):
        insp = inspect(sync_conn)
        return {
            table: {
                "columns": {col["name"]: str(col["type"]) for col in insp.get_columns(table)},
                "indexes": {idx["name"] for idx in insp.get_indexes(table)},
                "foreign_keys": insp.get_foreign_keys(table),
            }
            for table in _RAW_SQL_TABLE_COLUMNS
        }

    async with test_engine.connect() as conn:
        structure = await conn.run_sync(_structure)

    for table, expected in _RAW_SQL_TABLE_COLUMNS.items():
        actual_columns = structure[table]["columns"]
        assert set(actual_columns) == expected, (
            f"Column drift on raw-SQL table {table}: "
            f"missing={sorted(expected - set(actual_columns))}, "
            f"unexpected={sorted(set(actual_columns) - expected)}"
        )
        assert actual_columns == _RAW_SQL_TABLE_TYPES[table], (
            f"Column type drift on raw-SQL table {table}: "
            f"{actual_columns!r} != {_RAW_SQL_TABLE_TYPES[table]!r}"
        )

    assert structure["llm_models"]["indexes"] == {"ix_llm_models_position"}
    assert structure["user_notification_prefs"]["indexes"] == set()

    prefs_fks = structure["user_notification_prefs"]["foreign_keys"]
    assert len(prefs_fks) == 1, f"Expected exactly one FK on user_notification_prefs: {prefs_fks}"
    fk = prefs_fks[0]
    assert fk["referred_table"] == "users"
    assert fk["constrained_columns"] == ["user_id"]
    assert fk.get("options", {}).get("ondelete") == "CASCADE", (
        f"prefs.user_id FK must cascade on user delete (DSGVO hard-delete): {fk}"
    )
