"""experience points

Revision ID: 0006
Revises: 0005
"""

from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("characters", sa.Column("xp", sa.Integer(), nullable=False, server_default="0"))
    # Existing characters start at the minimum experience for their level.
    op.execute(
        "UPDATE characters SET xp = CASE level "
        "WHEN 2 THEN 300 WHEN 3 THEN 900 WHEN 4 THEN 2700 WHEN 5 THEN 6500 ELSE 0 END"
    )
    op.alter_column("characters", "xp", server_default=None)
    op.create_check_constraint(op.f("ck_characters_xp_positive"), "characters", "xp >= 0")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_characters_xp_positive"), "characters")
    op.drop_column("characters", "xp")
