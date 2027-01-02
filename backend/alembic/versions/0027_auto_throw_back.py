"""the switch for throwing caught missiles back

Revision ID: 0027
Revises: 0026
"""

from alembic import op
import sqlalchemy as sa

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("characters", sa.Column(
        "auto_throw_back", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("characters", "auto_throw_back", server_default=None)


def downgrade() -> None:
    op.drop_column("characters", "auto_throw_back")
