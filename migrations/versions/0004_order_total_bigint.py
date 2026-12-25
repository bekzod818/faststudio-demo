"""order total bigint

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-25 12:29:00.980647
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Totals are whole som; an integer avoids asyncpg's Decimal('1E+4').
    op.alter_column(
        "orders",
        "total",
        existing_type=sa.NUMERIC(precision=14, scale=0),
        type_=sa.BigInteger(),
        existing_nullable=False,
        postgresql_using="total::bigint",
    )


def downgrade() -> None:
    op.alter_column(
        "orders",
        "total",
        existing_type=sa.BigInteger(),
        type_=sa.NUMERIC(precision=14, scale=0),
        existing_nullable=False,
    )
