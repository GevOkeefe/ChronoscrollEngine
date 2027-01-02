"""the hours between known places, and what time it is in the story

Old games begin on their first morning, and get roads as the party travels.

Revision ID: 0028
Revises: 0027
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column(
        "roads", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.add_column("sessions", sa.Column(
        "clock", sa.Integer(), nullable=False, server_default="480"))


def downgrade() -> None:
    op.drop_column("sessions", "clock")
    op.drop_column("sessions", "roads")
