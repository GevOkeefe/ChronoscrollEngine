"""a person can be the Dungeon Master

Revision ID: 0009
Revises: 0008
"""

from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # No foreign key: sessions and players would then depend on each other.
    op.add_column("sessions", sa.Column("dm_player_id", sa.Uuid(as_uuid=False)))
    # The Dungeon Master's own entries belong to no character.
    op.alter_column("turns", "character_id", nullable=True)


def downgrade() -> None:
    op.execute("DELETE FROM turns WHERE character_id IS NULL")
    op.alter_column("turns", "character_id", nullable=False)
    op.drop_column("sessions", "dm_player_id")
