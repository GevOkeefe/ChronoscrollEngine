"""class resources and lasting effects

Revision ID: 0010
Revises: 0009
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("resources_used", "effects"):
        op.add_column(
            "characters",
            sa.Column(name, postgresql.JSONB(), nullable=False, server_default="{}"),
        )
        op.alter_column("characters", name, server_default=None)


def downgrade() -> None:
    op.drop_column("characters", "effects")
    op.drop_column("characters", "resources_used")
