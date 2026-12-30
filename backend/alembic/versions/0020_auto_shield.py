"""the Shield switch, and which spell lends temporary hit points

Revision ID: 0020
Revises: 0019
"""

from alembic import op
import sqlalchemy as sa

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("characters", sa.Column(
        "auto_shield", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("characters", sa.Column(
        "temp_from", sa.String(40), nullable=False, server_default=""))
    op.alter_column("characters", "auto_shield", server_default=None)
    op.alter_column("characters", "temp_from", server_default=None)


def downgrade() -> None:
    op.drop_column("characters", "temp_from")
    op.drop_column("characters", "auto_shield")
