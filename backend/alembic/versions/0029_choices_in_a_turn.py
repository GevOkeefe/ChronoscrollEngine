"""reactions that are off, automatic or asked about, and Heroic Inspiration

The four switches become settings by name. Saved characters keep what they had chosen.

Revision ID: 0029
Revises: 0028
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None

# The setting, its old column, and who could have switched it off on purpose.
SWITCHES = (
    ("shield", "auto_shield", "spells ? 'shield' OR feat_spells ? 'shield'"),
    ("counterspell", "auto_counterspell", "spells ? 'counterspell'"),
    ("cutting_words", "auto_cutting_words", "class_name = 'bard'"),
    ("throw_back", "auto_throw_back", "class_name = 'monk'"),
)


def upgrade() -> None:
    op.add_column("characters", sa.Column(
        "reactions", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))
    for key, column, owner in SWITCHES:
        op.execute(
            f"UPDATE characters SET reactions = reactions || jsonb_build_object('{key}', "
            f"CASE WHEN {column} THEN 'auto' ELSE 'off' END) WHERE {column} OR {owner}"
        )
        op.drop_column("characters", column)
    op.add_column("characters", sa.Column(
        "heroic_inspiration", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("characters", "heroic_inspiration")
    for key, column, _ in SWITCHES:
        op.add_column("characters", sa.Column(
            column, sa.Boolean(), nullable=False, server_default=sa.false()))
        op.execute(
            f"UPDATE characters SET {column} = COALESCE(reactions ->> '{key}', '') = 'auto'")
        op.alter_column("characters", column, server_default=None)
    op.drop_column("characters", "reactions")
