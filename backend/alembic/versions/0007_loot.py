"""loot

Revision ID: 0007
Revises: 0006
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sessions",
        sa.Column("loot", postgresql.JSONB(), nullable=False, server_default="{}"),
    )
    op.alter_column("sessions", "loot", server_default=None)


def downgrade() -> None:
    op.drop_column("sessions", "loot")
