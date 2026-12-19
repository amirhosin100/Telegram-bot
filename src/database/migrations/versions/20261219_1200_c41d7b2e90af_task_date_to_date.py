"""task date: timestamptz -> date

Revision ID: c41d7b2e90af
Revises: 9a5ee245f88c
Create Date: 2026-12-19 12:00:00.000000

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c41d7b2e90af'
down_revision: str | None = '9a5ee245f88c'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIMEZONE = 'Asia/Tehran'


def upgrade() -> None:
    # Existing rows keep the calendar day they had in Tehran time.
    op.alter_column(
        'tasks',
        'date',
        existing_type=sa.DateTime(timezone=True),
        type_=sa.Date(),
        existing_nullable=False,
        postgresql_using=f"(\"date\" AT TIME ZONE '{TIMEZONE}')::date",
    )


def downgrade() -> None:
    # A date becomes midnight (Tehran time) of that day.
    op.alter_column(
        'tasks',
        'date',
        existing_type=sa.Date(),
        type_=sa.DateTime(timezone=True),
        existing_nullable=False,
        postgresql_using=f"\"date\"::timestamp AT TIME ZONE '{TIMEZONE}'",
    )
