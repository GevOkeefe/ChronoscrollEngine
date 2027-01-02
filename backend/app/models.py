"""PostgreSQL schema. alembic/versions holds the matching migration."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Identity, Index, Integer, MetaData,
    String, Text, UniqueConstraint, Uuid, func, text, true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "ix": "ix_%(column_0_label)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s",
        "pk": "pk_%(table_name)s",
    })


def new_id() -> str:
    return str(uuid4())


def _pk() -> Mapped[str]:
    return mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)


def _fk(target: str, **kwargs) -> Mapped[str]:
    return mapped_column(
        Uuid(as_uuid=False), ForeignKey(target, ondelete="CASCADE"), nullable=False, **kwargs
    )


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class SessionRow(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = _pk()
    title: Mapped[str] = mapped_column(String(80))
    join_code: Mapped[str] = mapped_column(String(12), unique=True)
    provider_id: Mapped[str] = mapped_column(String(40))
    model_id: Mapped[str] = mapped_column(String(200))
    # How long the AI's replies are: short, normal or long (the host's choice).
    reply_length: Mapped[str] = mapped_column(String(10), server_default="normal", default="normal")
    # How often creatures cross the party's path: off, sometimes or often (game/wandering.py).
    encounters: Mapped[str] = mapped_column(
        String(10), server_default="sometimes", default="sometimes"
    )
    encounter: Mapped[dict] = mapped_column(JSONB)
    rest: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    loot: Mapped[dict] = mapped_column(JSONB, default=dict)
    companions: Mapped[list] = mapped_column(JSONB, default=list)
    active_spells: Mapped[list] = mapped_column(JSONB, default=list)
    # The campaign journal (game/journal.py), the last turn it covers, and the host's switch.
    journal: Mapped[dict] = mapped_column(
        JSONB, server_default=text("'{}'::jsonb"), default=dict
    )
    journal_through: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    journal_on: Mapped[bool] = mapped_column(Boolean, server_default=true(), default=True)
    # Where the party is (game/place.py).
    place: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"), default=dict)
    # The named places it has been to, the latest first.
    visited: Mapped[list] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb"), default=list
    )
    # The ways between them with their hours (game/atlas.py), and the minutes that have passed
    # in the story since midnight before the first day (game/clock.py).
    roads: Mapped[list] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb"), default=list
    )
    clock: Mapped[int] = mapped_column(Integer, server_default="480", default=480)
    # How long a player's turn in a fight may take (game/turn_clock.py); 0 is no limit.
    turn_seconds: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    # The player running the game in the AI's place, or None while the AI does.
    dm_player_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), nullable=True
    )
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = _created_at()


class AccountRow(Base):
    __tablename__ = "accounts"

    id: Mapped[str] = _pk()
    username: Mapped[str] = mapped_column(String(32), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = _created_at()


class AccountTokenRow(Base):
    """One logged-in device."""

    __tablename__ = "account_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[str] = _fk("accounts.id", index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()


class PlayerRow(Base):
    __tablename__ = "players"
    __table_args__ = (
        Index(
            "uq_players_account_seat", "account_id", "session_id", unique=True,
            postgresql_where=text("account_id IS NOT NULL AND removed_at IS NULL"),
        ),
    )

    id: Mapped[str] = _pk()
    # The account the seat is kept under, if its player has one.
    account_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True
    )
    session_id: Mapped[str] = _fk("sessions.id", index=True)
    display_name: Mapped[str] = mapped_column(String(40))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    is_host: Mapped[bool] = mapped_column(default=False)
    # Ability score sets the server rolled for this player; kept so they cannot reroll.
    ability_rolls: Mapped[list] = mapped_column(JSONB, default=list)
    # Set when the host removes the player. The row stays so past turns keep their author.
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _created_at()


class CharacterRow(Base):
    __tablename__ = "characters"
    __table_args__ = (
        CheckConstraint("level BETWEEN 1 AND 5", name="level_range"),
        CheckConstraint("max_hp >= 1", name="max_hp_positive"),
        CheckConstraint("hp BETWEEN 0 AND max_hp", name="hp_range"),
        CheckConstraint("temp_hp >= 0", name="temp_hp_positive"),
        CheckConstraint("hit_dice_remaining BETWEEN 0 AND level", name="hit_dice_range"),
        CheckConstraint("death_successes BETWEEN 0 AND 3", name="death_successes_range"),
        CheckConstraint("death_failures BETWEEN 0 AND 3", name="death_failures_range"),
        CheckConstraint("gold_cp >= 0", name="gold_positive"),
        CheckConstraint("xp >= 0", name="xp_positive"),
        # One character in play per player; retired ones are kept for the story.
        Index(
            "uq_characters_active_player", "player_id", unique=True,
            postgresql_where=text("retired_at IS NULL"),
        ),
    )

    id: Mapped[str] = _pk()
    session_id: Mapped[str] = _fk("sessions.id", index=True)
    player_id: Mapped[str] = _fk("players.id")
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    name: Mapped[str] = mapped_column(String(40))
    class_name: Mapped[str] = mapped_column(String(20))
    level: Mapped[int]
    abilities: Mapped[dict] = mapped_column(JSONB)
    hp: Mapped[int]
    max_hp: Mapped[int]
    temp_hp: Mapped[int] = mapped_column(default=0)
    temp_from: Mapped[str] = mapped_column(String(40), default="")
    armor_class: Mapped[int]
    # Which reactions are "off", "auto" or "ask"; see `rules/reactions.py`.
    reactions: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb"))
    features: Mapped[dict] = mapped_column(JSONB, default=dict)  # class features chosen
    # The Dungeon Master's reward, see `game/inspiration.py`.
    heroic_inspiration: Mapped[bool] = mapped_column(
        default=False, server_default=text("false"))
    hit_dice_remaining: Mapped[int]
    spell_slots: Mapped[dict] = mapped_column(JSONB)
    conditions: Mapped[list] = mapped_column(JSONB)
    death_successes: Mapped[int] = mapped_column(default=0)
    death_failures: Mapped[int] = mapped_column(default=0)
    race: Mapped[str] = mapped_column(String(30))
    subrace: Mapped[str] = mapped_column(String(30))
    subclass: Mapped[str] = mapped_column(String(30))
    background: Mapped[str] = mapped_column(String(30))
    alignment: Mapped[str] = mapped_column(String(30))
    gender: Mapped[str] = mapped_column(String(20), default="", server_default="")
    skills: Mapped[list] = mapped_column(JSONB)
    languages: Mapped[list] = mapped_column(JSONB)
    masteries: Mapped[list] = mapped_column(JSONB)
    spells: Mapped[list] = mapped_column(JSONB)
    gold_cp: Mapped[int]
    xp: Mapped[int]
    feat_spells: Mapped[list] = mapped_column(JSONB)
    feat_ability: Mapped[str] = mapped_column(String(3))
    feat_cast_used: Mapped[bool]
    resources_used: Mapped[dict] = mapped_column(JSONB, default=dict)
    effects: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = _created_at()

    items: Mapped[list["InventoryItemRow"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="InventoryItemRow.position"
    )


class InventoryItemRow(Base):
    __tablename__ = "inventory_items"
    __table_args__ = (CheckConstraint("quantity >= 1", name="quantity_positive"),)

    id: Mapped[str] = _pk()
    character_id: Mapped[str] = _fk("characters.id", index=True)
    name: Mapped[str] = mapped_column(String(80))
    quantity: Mapped[int]
    item_type: Mapped[str] = mapped_column(String(20))
    properties: Mapped[dict] = mapped_column(JSONB)
    worn: Mapped[bool] = mapped_column(default=False)
    charges_used: Mapped[int] = mapped_column(default=0)
    position: Mapped[int] = mapped_column(default=0)


class ChatRow(Base):
    """A message between seats. The AI never sees these.

    With no recipient it is party chat, shown to every seat. With one it is a whisper
    between a human Dungeon Master and one player, shown to those two only.
    """

    __tablename__ = "chat_messages"
    __table_args__ = (Index("ix_chat_messages_whispers", "session_id", "to_player_id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    session_id: Mapped[str] = _fk("sessions.id", index=True)
    player_id: Mapped[str] = _fk("players.id")
    to_player_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("players.id", ondelete="CASCADE"), nullable=True
    )
    text: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = _created_at()


class TurnRow(Base):
    __tablename__ = "turns"
    __table_args__ = (
        UniqueConstraint("session_id", "client_action_id"),
        UniqueConstraint("session_id", "sequence"),
    )

    id: Mapped[str] = _pk()
    session_id: Mapped[str] = _fk("sessions.id")
    # None for an entry the human Dungeon Master wrote or acted out.
    character_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("characters.id", ondelete="CASCADE"), nullable=True
    )
    sequence: Mapped[int]
    client_action_id: Mapped[str] = mapped_column(String(64))
    action_text: Mapped[str] = mapped_column(Text)
    intent: Mapped[dict] = mapped_column(JSONB)
    log: Mapped[list] = mapped_column(JSONB)
    # One tag per log line: "passed", "failed" or "" (empty for turns from before 0015).
    log_outcomes: Mapped[list] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb"), default=list
    )
    narrative: Mapped[str] = mapped_column(Text)
    notices: Mapped[list] = mapped_column(JSONB)
    provider_id: Mapped[str] = mapped_column(String(40))
    model_id: Mapped[str] = mapped_column(String(200))
    # What the model calls of this turn used, for the host's token meter.
    input_tokens: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    cached_tokens: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    created_at: Mapped[datetime] = _created_at()
