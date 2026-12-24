"""the campaign journal

Revision ID: 0017
Revises: 0016
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column(
        "journal", JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False))
    op.add_column("sessions", sa.Column(
        "journal_through", sa.Integer(), server_default="0", nullable=False))
    op.add_column("sessions", sa.Column(
        "journal_on", sa.Boolean(), server_default=sa.true(), nullable=False))


def downgrade() -> None:
    for name in ("journal_on", "journal_through", "journal"):
        op.drop_column("sessions", name)
