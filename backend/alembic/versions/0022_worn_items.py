"""worn items and spent charges

Everything carried used to count: the best armor the class can use, and a shield. Each
saved character now wears exactly those, so nobody's Armor Class changes.

Revision ID: 0022
Revises: 0021
"""

from uuid import uuid4

from alembic import op
import sqlalchemy as sa

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None

# The rules as they were then. This copy stays as it is when the app's rules change.
_ALL = ("light", "medium", "heavy", "shield")
_TRAINING = {
    "barbarian": ("light", "medium", "shield"), "bard": ("light",),
    "cleric": ("light", "medium", "shield"), "druid": ("light", "shield"), "fighter": _ALL,
    "paladin": _ALL, "ranger": ("light", "medium", "shield"), "rogue": ("light",),
    "warlock": ("light",),
}


def counted(class_name: str, dexterity: int, items: list[tuple[str, dict]]) -> list[str]:
    """The ids among (id, properties), in pack order, that made up the Armor Class."""
    dex, trained = (dexterity - 10) // 2, _TRAINING.get(class_name, ())
    best, shield = None, None
    for item_id, properties in items:
        kind = properties.get("armor")
        if kind not in trained:
            continue
        if kind == "shield":
            shield = item_id
            continue
        cap = properties.get("dex_cap")
        total = properties["base"] + (0 if cap == 0 else dex if cap is None else min(dex, cap))
        if best is None or total > best[0]:
            best = total, item_id
    return [i for i in (best and best[1], shield) if i]


def upgrade() -> None:
    op.add_column("inventory_items", sa.Column(
        "worn", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("inventory_items", sa.Column(
        "charges_used", sa.Integer(), nullable=False, server_default="0"))
    op.alter_column("inventory_items", "worn", server_default=None)
    op.alter_column("inventory_items", "charges_used", server_default=None)

    db = op.get_bind()
    packs: dict[tuple, list] = {}
    for row in db.execute(sa.text(
        "SELECT i.id, i.quantity, i.properties, c.id AS owner, c.class_name,"
        " COALESCE((c.abilities->>'dex')::int, 10) AS dex"
        " FROM inventory_items i JOIN characters c ON c.id = i.character_id"
        " WHERE i.properties ? 'armor' ORDER BY i.position, i.id"
    )):
        packs.setdefault((row.owner, row.class_name, row.dex), []).append(row)
    for (_, class_name, dex), rows in packs.items():
        worn = counted(class_name, dex, [(r.id, r.properties) for r in rows])
        for row in rows:
            if row.id not in worn:
                continue
            if row.quantity > 1:  # one of several is worn, the others stay in the pack
                db.execute(sa.text(
                    "INSERT INTO inventory_items (id, character_id, name, quantity, item_type,"
                    " properties, position, worn, charges_used)"
                    " SELECT :new, character_id, name, quantity - 1, item_type, properties,"
                    " position, false, 0 FROM inventory_items WHERE id = :id"
                ), {"new": str(uuid4()), "id": row.id})
            db.execute(sa.text(
                "UPDATE inventory_items SET worn = true, quantity = 1 WHERE id = :id"
            ), {"id": row.id})


def downgrade() -> None:
    op.drop_column("inventory_items", "charges_used")
    op.drop_column("inventory_items", "worn")
