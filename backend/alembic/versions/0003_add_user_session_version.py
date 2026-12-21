"""add users.session_version for server-side session revocation

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-21

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0003'
down_revision: str | Sequence[str] | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Per-user session version embedded as `ver` in issued session JWTs.
    # Logout increments it, so tokens from revoked sessions (and legacy tokens
    # without a `ver` claim) are rejected on subsequent requests. Existing rows
    # pick up the server default of 1.
    op.add_column(
        'users',
        sa.Column('session_version', sa.Integer(), server_default='1', nullable=False),
    )


def downgrade() -> None:
    op.drop_column('users', 'session_version')
