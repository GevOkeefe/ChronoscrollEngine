"""tokens used per turn

Revision ID: 0013
Revises: 0012
"""

from alembic import op
import sqlalchemy as sa

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

COLUMNS = ("input_tokens", "output_tokens", "cached_tokens")


def upgrade() -> None:
    for name in COLUMNS:
        op.add_column(
            "turns", sa.Column(name, sa.Integer(), server_default="0", nullable=False)
        )


def downgrade() -> None:
    for name in COLUMNS:
        op.drop_column("turns", name)
