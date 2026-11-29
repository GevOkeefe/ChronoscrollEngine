"""character creation options, rolled abilities and party rests

Revision ID: 0002
Revises: 0001
"""

import json

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

_TEXT_COLUMNS = {
    "race": "human", "subrace": "heartlander", "subclass": "", "background": "soldier",
    "alignment": "neutral",
}
_LIST_COLUMNS = {"skills": [], "languages": ["common"], "masteries": [], "spells": []}

# What the four original classes could do before choices existed.
_BEFORE = {
    "fighter": ("champion", ["athletics", "perception", "intimidation"], []),
    "rogue": ("thief", ["stealth", "sleight_of_hand", "perception", "deception",
                        "acrobatics"], []),
    "wizard": ("evoker", ["arcana", "history", "investigation", "insight"],
               ["fire_bolt", "magic_missile", "burning_hands", "scorching_ray", "fireball"]),
    "cleric": ("life", ["medicine", "religion", "insight", "persuasion"],
               ["sacred_flame", "cure_wounds", "healing_word", "guiding_bolt",
                "spirit_guardians"]),
}


def upgrade() -> None:
    jsonb = postgresql.JSONB(astext_type=sa.Text())
    op.add_column("sessions", sa.Column("rest", jsonb, nullable=True))
    op.add_column("players", sa.Column(
        "ability_rolls", jsonb, nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.alter_column("players", "ability_rolls", server_default=None)

    for name, default in _TEXT_COLUMNS.items():
        op.add_column("characters", sa.Column(
            name, sa.String(length=30), nullable=False, server_default=default))
    for name, default in _LIST_COLUMNS.items():
        op.add_column("characters", sa.Column(
            name, jsonb, nullable=False,
            server_default=sa.text(f"'{json.dumps(default)}'::jsonb")))
    op.add_column("characters", sa.Column(
        "gold_cp", sa.Integer(), nullable=False, server_default="0"))

    backfill = sa.text(
        "UPDATE characters SET subclass = :subclass, skills = CAST(:skills AS jsonb), "
        "spells = CAST(:spells AS jsonb) WHERE class_name = :class_name"
    )
    for class_name, (subclass, skills, spells) in _BEFORE.items():
        op.execute(backfill.bindparams(
            class_name=class_name, subclass=subclass, skills=json.dumps(skills),
            spells=json.dumps(spells),
        ))

    for name in (*_TEXT_COLUMNS, *_LIST_COLUMNS, "gold_cp"):
        op.alter_column("characters", name, server_default=None)
    op.create_check_constraint(
        op.f("ck_characters_gold_positive"), "characters", "gold_cp >= 0")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_characters_gold_positive"), "characters")
    for name in ("gold_cp", *_LIST_COLUMNS, *_TEXT_COLUMNS):
        op.drop_column("characters", name)
    op.drop_column("players", "ability_rolls")
    op.drop_column("sessions", "rest")
