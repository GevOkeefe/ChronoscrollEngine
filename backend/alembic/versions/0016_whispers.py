"""whispers: a chat message with one recipient

Revision ID: 0016
Revises: 0015
"""

from alembic import op
import sqlalchemy as sa

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "chat_messages",
        sa.Column(
            "to_player_id", sa.Uuid(as_uuid=False),
            sa.ForeignKey("players.id", ondelete="CASCADE"), nullable=True,
        ),
    )
    op.create_index(
        "ix_chat_messages_whispers", "chat_messages", ["session_id", "to_player_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_chat_messages_whispers", table_name="chat_messages")
    op.drop_column("chat_messages", "to_player_id")
