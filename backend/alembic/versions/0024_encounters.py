"""how often creatures cross the party's path

Revision ID: 0024
Revises: 0023
"""

from alembic import op
import sqlalchemy as sa

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column(
        "encounters", sa.String(10), server_default="sometimes", nullable=False))


def downgrade() -> None:
    op.drop_column("sessions", "encounters")
