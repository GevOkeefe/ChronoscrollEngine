"""chosen class features and the Cutting Words switch

Revision ID: 0023
Revises: 0022
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("characters", sa.Column(
        "features", postgresql.JSONB(), nullable=False, server_default="{}"))
    op.add_column("characters", sa.Column(
        "auto_cutting_words", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column("characters", "features", server_default=None)
    op.alter_column("characters", "auto_cutting_words", server_default=None)


def downgrade() -> None:
    op.drop_column("characters", "auto_cutting_words")
    op.drop_column("characters", "features")
