"""the places the party has been to

Revision ID: 0026
Revises: 0025
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column(
        "visited", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False))
    # Where the party of a running game is now is the first place on its list. "A forest
    # trail" is no name; see `remember` in game/place.py.
    op.execute(r"""
        UPDATE sessions SET visited = jsonb_build_array(
            jsonb_build_object('kind', place->>'kind', 'name', place->>'name'))
        WHERE coalesce(place->>'kind', '') <> '' AND coalesce(place->>'name', '') <> ''
          AND place->>'name' !~* '^(an?|some)\s'
    """)


def downgrade() -> None:
    op.drop_column("sessions", "visited")
