"""The state of the game as the AI Dungeon Master is told it."""

import json

from app.game import light, magic
from app.game.ailments import told
from app.game.aloft import aloft
from app.game.ambush import sneaking
from app.game.archery import stays_back
from app.game.engine import TurnContext
from app.rules import features
from app.rules.character import Character
from app.rules.data import MONSTERS
from app.rules.monsters import ALL_MONSTERS
from app.rules.resources import daily_spells
from app.rules.origins import ALIGNMENTS, BACKGROUNDS, FEATS, LANGUAGES, RACES

# What the server keeps count of and the story has no use for.
_INNER = {"stunned_by", "stunned_turns", "opened", "engaged", "reacted", "spent", "reckless",
          "hidden", "invisible", "ethereal", "possesses", "fades"}


def _character_state(
    c: Character, acting: bool, armor_class: int, harm: list[str], flying: bool
) -> dict:
    """Full detail for the acting character; just enough about everyone else."""
    entry = {
        "id": c.id, "name": c.name, "class": c.class_name, "level": c.level,
        "race": f"{RACES[c.race].label} ({RACES[c.race].subraces[c.subrace].label})",
        "alignment": ALIGNMENTS[c.alignment],
        **({"gender": c.gender} if c.gender else {}),
        "languages": [LANGUAGES[key] for key in c.languages],
        "hp": c.hp, "max_hp": c.max_hp, "status": c.status,
        **({"heroic_inspiration": True} if c.heroic_inspiration else {}),
        "conditions": c.conditions, **({"suffers": harm} if harm else {}),
        **({"flying": True} if flying else {}),
    }
    if acting:
        entry |= {
            "subclass": c.subclass_rules.label if c.subclass_rules else "",
            "background": BACKGROUNDS[c.background].label,
            "feat": FEATS[c.feat].label,
            "armor_class": armor_class,
            "gold_gp": c.gold_cp / 100,
            "spell_slots": {lvl: p.remaining for lvl, p in c.spell_slots.items()},
            "known_spells": [*c.spells, *c.feat_spells, *daily_spells(c)],
            "features": features.told(c),
            "items": [
                f"{i.name}{f' x{i.quantity}' if i.quantity > 1 else ''}"
                f"{(' (held)' if i.place == 'held' else ' (worn)') if i.worn else ''}"
                f"{' (cursed)' if i.curse_known else ''}"
                for i in c.items
            ],
        }
    # Empty values cost tokens and tell the model nothing.
    return {key: value for key, value in entry.items() if value not in ("", [], {})}


def state_json(turn: TurnContext) -> str:
    state = {
        "acting_character_id": turn.actor_id,
        "characters": [
            _character_state(c, c.id == turn.actor_id, turn.armor_class(c), told(turn.state, c.id),
                             aloft(turn.state, c))
            for c in turn.state.characters.values()
        ],
        "enemies": [
            {k: v for k, v in e.model_dump(exclude=_INNER).items()
             if v not in (False, [])}
            | {"armor_class": turn.enemy_armor_class(e)}
            | ({"stunned": True} if e.stunned_by else {})
            | ({"secret": f"passes for a plain {pose.replace('-', ' ')}; the party does not know "
                          "better until it changes shape or dies"}
               if (pose := MONSTERS[e.monster].poses_as) else {})
            | ({"shoots": True} if stays_back(turn.state, e) else {})
            | ({"on_the_ethereal_plane": True} if e.ethereal else
               {"out_of_sight": True} if e.hidden else {})
            | ({"controls_the_body_of": host.name, "hp": host.hp, "max_hp": host.max_hp}
               if (host := turn.host(e)) else {})
            | ({"invisible": True} if turn.unseen_foe(e) else {})
            for e in turn.living_enemies()
        ],
    }
    if how := light.told(turn.state):
        state["light"] = how
    if quiet := sneaking(turn.state):
        # Who notices them is not for the model to say.
        state["sneaking_unnoticed"] = quiet
    if turn.state.spells:
        state["active_spells"] = magic.told(turn.state)
    if turn.state.companions:
        characters = turn.state.characters
        state["companions"] = [
            {"name": c.name, "creature": ALL_MONSTERS[c.monster].name, "kind": c.kind,
             "owner": characters[c.owner_id].name, "hp": c.hp}
            for c in turn.state.companions
        ]
    text = json.dumps(state, separators=(",", ":"))
    return text.replace("<", "\\u003c").replace(">", "\\u003e")
