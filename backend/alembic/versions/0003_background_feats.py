"""background feats

Revision ID: 0003
Revises: 0002
"""

import json

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

# Characters made before feats existed never made these choices, so they get defaults:
# background -> (ability, cantrip candidates, level 1 candidates)
_MAGIC = {
    "acolyte": ("wis", ["guidance", "light", "mending", "thaumaturgy", "sacred_flame"],
                ["bless", "healing_word", "cure_wounds", "command"]),
    "outlander": ("wis", ["druidcraft", "guidance", "produce_flame", "mending"],
                  ["goodberry", "longstrider", "entangle", "cure_wounds"]),
    "sage": ("int", ["mage_hand", "light", "fire_bolt", "mending", "prestidigitation"],
             ["shield", "mage_armor", "magic_missile", "sleep"]),
}
_SKILLED = ("merchant", "entertainer", "noble")
_SKILL_CANDIDATES = [
    "perception", "insight", "persuasion", "stealth", "athletics", "investigation",
]


def upgrade() -> None:
    jsonb = postgresql.JSONB(astext_type=sa.Text())
    op.add_column("characters", sa.Column(
        "feat_spells", jsonb, nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.add_column("characters", sa.Column(
        "feat_ability", sa.String(length=3), nullable=False, server_default=""))
    op.add_column("characters", sa.Column(
        "feat_cast_used", sa.Boolean(), nullable=False, server_default=sa.false()))

    connection = op.get_bind()
    rows = connection.execute(
        sa.text("SELECT id, background, skills, spells FROM characters")
    ).mappings().all()
    for row in rows:
        if row["background"] in _MAGIC:
            ability, cantrips, levelled = _MAGIC[row["background"]]
            known = set(row["spells"])
            chosen = [
                *[s for s in cantrips if s not in known][:2],
                *[s for s in levelled if s not in known][:1],
            ]
            connection.execute(
                sa.text("UPDATE characters SET feat_spells = CAST(:spells AS jsonb), "
                        "feat_ability = :ability WHERE id = :id"),
                {"spells": json.dumps(chosen), "ability": ability, "id": row["id"]},
            )
        elif row["background"] in _SKILLED:
            extra = [s for s in _SKILL_CANDIDATES if s not in row["skills"]][:3]
            connection.execute(
                sa.text("UPDATE characters SET skills = CAST(:skills AS jsonb) "
                        "WHERE id = :id"),
                {"skills": json.dumps(sorted([*row["skills"], *extra])), "id": row["id"]},
            )

    for name in ("feat_spells", "feat_ability", "feat_cast_used"):
        op.alter_column("characters", name, server_default=None)


def downgrade() -> None:
    for name in ("feat_cast_used", "feat_ability", "feat_spells"):
        op.drop_column("characters", name)
