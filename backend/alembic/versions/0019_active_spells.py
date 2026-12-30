"""spells that last, with their targets and concentration

Revision ID: 0019
Revises: 0018
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column(
        "active_spells", postgresql.JSONB(), nullable=False, server_default="[]"))
    op.alter_column("sessions", "active_spells", server_default=None)


def downgrade() -> None:
    op.drop_column("sessions", "active_spells")
