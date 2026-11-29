"""player accounts

Revision ID: 0011
Revises: 0010
"""

from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
        nullable=False,
    )


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("username", sa.String(32), nullable=False),
        sa.Column("password_hash", sa.String(200), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name="pk_accounts"),
        sa.UniqueConstraint("username", name="uq_accounts_username"),
    )
    op.create_table(
        "account_tokens",
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("account_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("token_hash", name="pk_account_tokens"),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name="fk_account_tokens_account_id",
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_account_tokens_account_id", "account_tokens", ["account_id"])
    op.add_column("players", sa.Column("account_id", sa.Uuid(as_uuid=False)))
    op.create_foreign_key(
        "fk_players_account_id", "players", "accounts", ["account_id"], ["id"],
        ondelete="SET NULL",
    )
    # One seat per account in each game.
    op.create_index(
        "uq_players_account_seat", "players", ["account_id", "session_id"], unique=True,
        postgresql_where=sa.text("account_id IS NOT NULL AND removed_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_players_account_seat", table_name="players")
    op.drop_constraint("fk_players_account_id", "players", type_="foreignkey")
    op.drop_column("players", "account_id")
    op.drop_table("account_tokens")
    op.drop_table("accounts")
