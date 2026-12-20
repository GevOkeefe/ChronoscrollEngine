"""host's reply length setting

Revision ID: 0014
Revises: 0013
"""

from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sessions",
        sa.Column("reply_length", sa.String(10), server_default="normal", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("sessions", "reply_length")
