"""retired characters, so a player whose character died can make another

Revision ID: 0005
Revises: 0004
"""

from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("characters", sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True))
    op.drop_constraint("uq_characters_player_id", "characters", type_="unique")
    op.create_index(
        "uq_characters_active_player", "characters", ["player_id"], unique=True,
        postgresql_where=sa.text("retired_at IS NULL"),
    )


def downgrade() -> None:
    # Fails if any player has a retired character, rather than deleting it.
    op.drop_index("uq_characters_active_player", table_name="characters")
    op.create_unique_constraint("uq_characters_player_id", "characters", ["player_id"])
    op.drop_column("characters", "retired_at")
