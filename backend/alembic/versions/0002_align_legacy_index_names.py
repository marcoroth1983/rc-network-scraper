"""align legacy index names

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-08

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: str | Sequence[str] | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Pre-Alembic databases carry BOTH the canonical create_all indexes (ORM
    # index=True names, created on every boot by the old init_db's create_all)
    # AND the raw-SQL duplicates on the same columns (verified 2026-11-08 on the
    # dev CT: ix_push_subscriptions_user_id + ix_push_subscriptions_user BOTH exist,
    # same for ix_login_events_user_id / idx_login_events_user_id).
    # 0002 therefore: drop the redundant legacy duplicates (identical btree
    # definitions — zero capability loss, one less write overhead) and rename the
    # single legacy index that has no canonical counterpart (logged_in_at had no
    # index=True pre-PLAN-039). No-op on fresh databases.
    op.execute("DROP INDEX IF EXISTS ix_push_subscriptions_user")
    op.execute("DROP INDEX IF EXISTS idx_login_events_user_id")
    op.execute("ALTER INDEX IF EXISTS idx_login_events_logged_in_at "
               "RENAME TO ix_login_events_logged_in_at")


def downgrade() -> None:
    op.execute("CREATE INDEX IF NOT EXISTS ix_push_subscriptions_user "
               "ON push_subscriptions (user_id)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_login_events_user_id "
               "ON login_events (user_id)")
    op.execute("ALTER INDEX IF EXISTS ix_login_events_logged_in_at "
               "RENAME TO idx_login_events_logged_in_at")
