"""Mapping between database rows, engine state and client snapshots."""

import re
from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.game import atlas, clock, combat, light, magic
from app.game.aloft import aloft
from app.game.archery import stays_back, web_cutters
from app.game.beast import beast_view
from app.game.engine import (
    ActiveSpell, Companion, Encounter, GameState, Loot, LootItem, RestProposal, TurnContext,
)
from app.game.journal import Journal, name_key
from app.game.place import Place, known_places, place_of
from app.game.possession import host_of
from app.game.ailments import weigh
from app.game.loot import search_blocker
from app.game.travel import plan
from app.game.wearing import copy_price
from app.models import (
    CharacterRow, ChatRow, InventoryItemRow, PlayerRow, SessionRow, TurnRow,
)
from app.rules import features
from app.rules.character import Character, Item
from app.rules.choosing import pending, settle, swaps
from app.rules import gear, reactions
from app.rules.data import ABILITIES, SKILLS
from app.rules.items import description
from app.rules.monsters import ALL_MONSTERS
from app.rules.origins import ALIGNMENTS, BACKGROUNDS, FEATS, LANGUAGES, RACES
from app.rules.progression import can_level_up, level_up_choices, next_level_xp
from app.rules.resources import ability_view, daily_spells, resource_view
from app.rules.sheet import sheet_figures
from app.rules.spells import SPELLS

SNAPSHOT_TURNS = 50
SNAPSHOT_MESSAGES = 100

_SCALARS = (
    "name", "class_name", "level", "abilities", "hp", "max_hp", "temp_hp", "temp_from",
    "armor_class", "reactions", "heroic_inspiration",
    "hit_dice_remaining", "conditions", "death_successes", "death_failures", "race",
    "subrace", "subclass", "background", "alignment", "gender", "skills", "languages", "masteries",
    "spells", "gold_cp", "feat_spells", "feat_ability", "feat_cast_used", "xp",
    "resources_used", "effects", "features",
)


def to_character(row: CharacterRow) -> Character:
    return Character(
        id=row.id,
        player_id=row.player_id,
        spell_slots=row.spell_slots,
        items=[
            Item(id=i.id, name=i.name, quantity=i.quantity, item_type=i.item_type,
                 properties=i.properties, worn=i.worn, charges_used=i.charges_used)
            for i in row.items
        ],
        **{name: getattr(row, name) for name in _SCALARS},
    )


async def _character_rows(db: AsyncSession, session: SessionRow) -> list[CharacterRow]:
    """Characters still in the party; those of removed players are left untouched.

    A person running the game sits out of the party: their character is kept, but
    takes no part in turns, loot or rests until the AI is Dungeon Master again.
    """
    query = (
        select(CharacterRow)
        .join(PlayerRow, PlayerRow.id == CharacterRow.player_id)
        .where(
            CharacterRow.session_id == session.id, PlayerRow.removed_at.is_(None),
            CharacterRow.retired_at.is_(None),
        )
        .order_by(CharacterRow.created_at, CharacterRow.id)
    )
    if session.dm_player_id:
        query = query.where(CharacterRow.player_id != session.dm_player_id)
    return list((await db.scalars(query)).all())


async def character_names(db: AsyncSession, session_id: str) -> dict[str, str]:
    """Everyone who ever played, so old turns can still be attributed."""
    rows = await db.execute(
        select(CharacterRow.id, CharacterRow.name)
        .where(CharacterRow.session_id == session_id)
    )
    return {character_id: name for character_id, name in rows}


async def load_state(db: AsyncSession, session: SessionRow) -> GameState:
    rows = await _character_rows(db, session)
    state = GameState(
        characters={row.id: to_character(row) for row in rows},
        encounter=Encounter.model_validate(session.encounter),
        rest=RestProposal.model_validate(session.rest) if session.rest else None,
        loot=Loot.model_validate(session.loot or {}),
        companions=[Companion.model_validate(c) for c in session.companions or []],
        spells=[ActiveSpell.model_validate(s) for s in session.active_spells or []],
    )
    state.encounter.light = place_of(session).light
    if state.encounter.light != "dark":  # the next dark place finds the light burning
        state.encounter.doused = False
    tidy(state)
    return state


def tidy(state: GameState) -> None:
    """Drop every trace of characters who have left, and keep the turn playable."""
    for entry in list(state.encounter.order):
        if entry.side == "party" and entry.id not in state.characters:
            combat.leave(state, entry.id)
    combat.repair(state)
    magic.tidy(state)
    state.encounter.afflictions = [
        a for a in state.encounter.afflictions if a.target_id in state.characters
    ]
    for enemy in state.encounter.enemies:  # nobody is left to end it
        if enemy.stunned_by and enemy.stunned_by not in state.characters:
            enemy.stunned_by, enemy.stunned_turns = "", 0
    for character in state.characters.values():  # one from before a feature existed
        settle(character)
    weigh(state)  # someone from another game leaves its harm behind
    state.companions = [c for c in state.companions if c.owner_id in state.characters]
    if state.rest:
        if state.rest.proposed_by not in state.characters:
            state.rest = None
        else:
            state.rest.plans = {
                k: v for k, v in state.rest.plans.items() if k in state.characters
            }


async def reseat_party(db: AsyncSession, session: SessionRow, state: GameState) -> None:
    """After the Dungeon Master changes: seat or remove that person's character."""
    rows = await _character_rows(db, session)
    state.characters = {
        row.id: state.characters.get(row.id) or to_character(row) for row in rows
    }
    tidy(state)


def _apply(row: CharacterRow, character: Character) -> None:
    """Copy a character, inventory included, onto its database row."""
    for name in _SCALARS:
        setattr(row, name, getattr(character, name))
    row.spell_slots = {k: v.model_dump() for k, v in character.spell_slots.items()}

    existing = {item.id: item for item in row.items}
    items = []
    for position, item in enumerate(character.items):
        item_row = existing.get(item.id) or InventoryItemRow(id=item.id)
        item_row.name = item.name
        item_row.quantity = item.quantity
        item_row.item_type = item.item_type
        item_row.properties = item.properties
        item_row.worn = item.worn
        item_row.charges_used = item.charges_used
        item_row.position = position
        items.append(item_row)
    row.items = items  # delete-orphan removes anything no longer carried


def insert_character(db: AsyncSession, session_id: str, character: Character) -> None:
    row = CharacterRow(
        id=character.id, session_id=session_id, player_id=character.player_id, items=[]
    )
    _apply(row, character)
    db.add(row)


async def save_state(db: AsyncSession, session: SessionRow, state: GameState) -> None:
    rows = {row.id: row for row in await _character_rows(db, session)}
    for character in state.characters.values():
        if character.id in rows:  # departed characters are left as they were
            _apply(rows[character.id], character)
    session.encounter = state.encounter.model_dump()
    session.rest = state.rest.model_dump() if state.rest else None
    session.loot = state.loot.model_dump()
    session.companions = [c.model_dump() for c in state.companions]
    session.active_spells = [s.model_dump() for s in state.spells]


def _described(item: Item | LootItem) -> dict:
    """An item plus what the reference data says about it (never stored or sent to the DM)."""
    curse = gear.look_up(item.name, item.item_type).curse
    known = bool(curse and item.properties.get("curse_known"))
    return {
        **item.model_dump(), "description": description(item.name, known),
        "works": gear.works(
            item.name, item.item_type, str(item.properties.get("resists", ""))),
        "curse": curse.about if known else "",
    }


def _carried(character: Character, item: Item) -> dict:
    """An item in someone's pack: also where it is worn and what its charges can do."""
    known = item.gear
    charges = known.charges
    return _described(item) | {
        "place": item.place,
        "attunes": known.attunes,
        "cannot_wear": character.wear_blocker(item) if item.place and not item.worn else "",
        "scroll": known.scroll,
        "cannot_read": character.scroll_blocker(item) if known.scroll else "",
        "copy": {
            "price_gp": copy_price(character, SPELLS[known.scroll]),
            "dc": 10 + SPELLS[known.scroll].level,
        } if known.scroll and not character.copy_blocker(item) else None,
        "charges": {
            "max": item.charges_max, "left": item.charges_left,
            "casts": [
                {"spell": c.spell, "cost": c.cost,
                 "most": (c.most or item.charges_max) if c.rises else c.cost}
                for c in charges.casts
            ],
            "on_hit": charges.strike.most if charges.strike else 0,
            "by_itself": charges.by_itself,
        } if charges else None,
    }


def character_view(character: Character) -> dict:
    """The character sheet payload: stored values plus everything derived from them."""
    rules = character.rules
    race = RACES[character.race]
    subrace = race.subraces[character.subrace]
    background = BACKGROUNDS[character.background]
    subclass = character.subclass_rules
    traits = [race.trait, subrace.trait, rules.summary, background.feature]
    if subclass:
        traits.append(f"{subclass.label}: {subclass.feature}")
    feat = FEATS[character.feat]
    return {
        "feat": character.feat,
        "feat_label": feat.label,
        "feat_description": feat.description,
        **character.model_dump(),
        "items": [_carried(character, item) for item in character.items],
        "attuned": [len(character.attuned()), gear.MAX_ATTUNED],
        "scores": {a: character.score(a) for a in ABILITIES},
        "class_label": rules.label,
        "hit_die": rules.hit_die,
        "status": character.status,
        "proficiency_bonus": character.proficiency_bonus,
        "modifiers": {a: character.modifier(a) for a in ABILITIES},
        "saving_throws": {a: character.save_modifier(a) for a in ABILITIES},
        "skills": {s: character.skill_modifier(s) for s in SKILLS},
        "proficient_skills": character.skills,
        "subclass_label": subclass.label if subclass else "",
        "race_label": race.label,
        "subrace_label": subrace.label,
        "background_label": background.label,
        "alignment_label": ALIGNMENTS[character.alignment],
        "language_labels": [LANGUAGES[key] for key in character.languages],
        "spell_names": [SPELLS[key].name for key in character.spells],
        "traits": [*traits, *features.described(character)],
        "choices": pending(character) if character.status != "dead" else [],
        "at_will": character.at_will,
        "daily_spells": daily_spells(character),
        "swaps": swaps(character) if character.status != "dead" else [],
        # What the player adds to an action by ticking a box.
        "talents": [
            f for f in ("reckless", "stunning_strike", "fast_hands") if character.has(f)
        ],
        "caster": rules.caster,
        "resources": resource_view(character),
        "abilities_available": ability_view(character),
        "reactions": reactions.view(character),
        **sheet_figures(character),
        "next_level_xp": next_level_xp(character.level),
        "level_up": level_up_choices(character) if can_level_up(character) else None,
    }


def turn_view(row: TurnRow) -> dict:
    return {
        "id": row.id,
        "sequence": row.sequence,
        "client_action_id": row.client_action_id,
        "character_id": row.character_id,
        "action_text": row.action_text,
        "intent": row.intent,
        "log": row.log,
        "log_outcomes": row.log_outcomes,
        "narrative": row.narrative,
        "notices": row.notices,
        "provider_id": row.provider_id,
        "model_id": row.model_id,
        "input_tokens": row.input_tokens,
        "output_tokens": row.output_tokens,
        "cached_tokens": row.cached_tokens,
        "created_at": row.created_at.isoformat(),
    }


async def recent_turns(
    db: AsyncSession, session_id: str, limit: int, told: bool = False
) -> list[TurnRow]:
    """The latest turns, oldest first. `told` leaves out the first part of a turn in a
    fight, which the entry at its end tells once more."""
    query = (
        select(TurnRow)
        .where(TurnRow.session_id == session_id, *([~UNTOLD] if told else []))
        .order_by(TurnRow.sequence.desc())
        .limit(limit)
    )
    return list(reversed((await db.scalars(query)).all()))


async def turns_before(
    db: AsyncSession, session_id: str, before: int, limit: int
) -> list[TurnRow]:
    """The turns just older than sequence `before`, oldest first."""
    query = (
        select(TurnRow)
        .where(TurnRow.session_id == session_id, TurnRow.sequence < before)
        .order_by(TurnRow.sequence.desc())
        .limit(limit)
    )
    return list(reversed((await db.scalars(query)).all()))


def companion_view(companion: Companion) -> dict:
    creature = ALL_MONSTERS[companion.monster]
    return {
        **companion.model_dump(),
        "creature": creature.name,
        "armor_class": companion.armor_class,
        "can_attack": companion.can_attack,
        "attacks": [
            f"{a.name} +{a.to_hit} ({', '.join(f'{d} {t}'.strip() for d, t in a.damage)})"
            for a in creature.attacks
        ] if companion.can_attack else [],
    }


def chat_view(row: ChatRow, name: str) -> dict:
    return {
        "id": row.id, "player_id": row.player_id, "name": name, "text": row.text,
        "created_at": row.created_at.isoformat(),
    }


async def recent_chat(db: AsyncSession, session_id: str) -> list[dict]:
    query = (
        select(ChatRow, PlayerRow.display_name)
        .join(PlayerRow, PlayerRow.id == ChatRow.player_id)
        # Whispers never enter the snapshot, which every seat receives.
        .where(ChatRow.session_id == session_id, ChatRow.to_player_id.is_(None))
        .order_by(ChatRow.id.desc())
        .limit(SNAPSHOT_MESSAGES)
    )
    return [chat_view(row, name) for row, name in reversed((await db.execute(query)).all())]


def whisper_view(row: ChatRow, name: str, to_name: str) -> dict:
    return {**chat_view(row, name), "to_player_id": row.to_player_id, "to_name": to_name}


async def recent_whispers(db: AsyncSession, session_id: str, player_id: str) -> list[dict]:
    """The whispers this seat sent or received, oldest first."""
    sender, recipient = aliased(PlayerRow), aliased(PlayerRow)
    query = (
        select(ChatRow, sender.display_name, recipient.display_name)
        .join(sender, sender.id == ChatRow.player_id)
        .join(recipient, recipient.id == ChatRow.to_player_id)
        .where(
            ChatRow.session_id == session_id,
            or_(ChatRow.player_id == player_id, ChatRow.to_player_id == player_id),
        )
        .order_by(ChatRow.id.desc())
        .limit(SNAPSHOT_MESSAGES)
    )
    rows = reversed((await db.execute(query)).all())
    return [whisper_view(row, name, to_name) for row, name, to_name in rows]


async def token_usage(db: AsyncSession, session_id: str) -> dict:
    """What the model has used in this game so far (every turn, not only the recent ones)."""
    row = (await db.execute(
        select(
            func.coalesce(func.sum(TurnRow.input_tokens), 0),
            func.coalesce(func.sum(TurnRow.output_tokens), 0),
            func.coalesce(func.sum(TurnRow.cached_tokens), 0),
            func.count().filter(TurnRow.input_tokens + TurnRow.output_tokens > 0),
        ).where(TurnRow.session_id == session_id)
    )).one()
    return {"input": int(row[0]), "output": int(row[1]), "cached": int(row[2]),
            "turns": int(row[3])}


# Entries that are no part of the story: an action after which the turn stayed open (the
# entry at its end tells it, see `open_turn.py`), and a reward.
UNTOLD = TurnRow.intent.has_key("untold")


def _bonus_options(state: GameState) -> list[str]:
    """What the turn is still open for, once its action is taken."""
    encounter = state.encounter
    if not encounter.acted or encounter.active_id not in state.characters:
        return []
    return TurnContext(state, encounter.active_id).bonus_options()


async def build_snapshot(db: AsyncSession, session_id: str) -> dict:
    session = await db.get_one(SessionRow, session_id)
    state = await load_state(db, session)
    players = await db.scalars(
        select(PlayerRow)
        .where(PlayerRow.session_id == session_id, PlayerRow.removed_at.is_(None))
        .order_by(PlayerRow.created_at, PlayerRow.id)
    )
    names = await character_names(db, session_id)
    places, here = known_places(session), place_of(session)

    def away(known: dict) -> int:
        """The hours to a known place from where the party is."""
        there = Place(kind=known["kind"], name=known["name"])
        at_it = here.name and name_key(here.name) == name_key(there.name)
        return 0 if at_it else plan(places, session.roads, here, there).hours

    return {
        "version": session.version,
        "session": {
            "id": session.id,
            "title": session.title,
            "join_code": session.join_code,
            "provider_id": session.provider_id,
            "model_id": session.model_id,
            "dm_player_id": session.dm_player_id,
            "reply_length": session.reply_length,
            "encounters": session.encounters,
            "journal_on": session.journal_on,
            "turn_seconds": session.turn_seconds,
        },
        "players": [
            {"id": p.id, "display_name": p.display_name, "is_host": p.is_host,
             "linked": p.account_id is not None}
            for p in players
        ],
        "characters": [
            {**character_view(c), "armor_class": magic.armor_class(state, c)}
            | ({"flying": True} if aloft(state, c) else {}) | beast_view(state, c)
            | ({"web_cutters": web_cutters(c)} if any(
                a.clings for a in state.encounter.afflictions) else {})
            for c in state.characters.values()
        ],
        "spells": magic.view(state),
        "former_characters": [
            {"id": key, "name": name} for key, name in names.items()
            if key not in state.characters
        ],
        "encounter": state.encounter.model_dump(exclude={"untold"}) | {
            "bonus_options": _bonus_options(state), "enemies": [
            e.model_dump() | {
                "monster": ALL_MONSTERS[e.monster].poses_as or e.monster,  # a secret
                "armor_class": magic.enemy_armor_class(state, e),
                "shoots": e.hp > 0 and stays_back(state, e),
                "out_of_sight": e.hp > 0 and e.hidden > 0,
            } | ({  # blows at it strike the body it is in
                "armor_class": magic.armor_class(state, host), "hp": host.hp,
                "max_hp": host.max_hp,
            } if e.hp > 0 and (host := host_of(state, e)) else {})
            for e in state.encounter.enemies
        ]},
        "rest": state.rest.model_dump() if state.rest else None,
        "loot": {
            "items": [_described(item) for item in state.loot.items],
            "gold_cp": state.loot.gold_cp,
            "bodies": [body.name for body in state.loot.remains],
            "search_blocked": search_blocker(state),
        },
        "turns": [turn_view(t) for t in await recent_turns(db, session_id, SNAPSHOT_TURNS)],
        "companions": [companion_view(c) for c in state.companions],
        "chat": await recent_chat(db, session_id),
        "usage": await token_usage(db, session_id),
        "journal": Journal.model_validate(session.journal).view(),
        "place": here.view(),
        "light": light.view(state) if state.encounter.light == "dark" else None,
        "places": [{**one, "hours": away(one)} for one in atlas.drawn(places, session.roads)],
        "roads": session.roads if places else [],
        "clock": clock.view(session.clock),
    }


EXPORT_TURNS = 5000  # a safety cap for one file
_MARKDOWN_SPECIAL = re.compile(r"([\\`*_\[\]<>#|])")
_UNNAMED = {"rest", "travel", "encounter", "skip"}  # told without a speaker, as the story shows them


def _markdown_text(text: str) -> str:
    """Player and model text, made inert: no formatting, links or HTML in a viewer."""
    return _MARKDOWN_SPECIAL.sub(r"\\\1", text)


async def story_markdown(db: AsyncSession, session: SessionRow) -> str:
    """The whole story as Markdown: each action, its narration and its dice lines.

    Only what every seat already sees in the story: no chat, whispers or notices.
    """
    names = await character_names(db, session.id)
    rows = list(await db.scalars(
        select(TurnRow).where(TurnRow.session_id == session.id)
        .order_by(TurnRow.sequence).limit(EXPORT_TURNS + 1)
    ))
    parts = [
        f"# {_markdown_text(session.title)}",
        f"Exported {datetime.now(UTC):%Y-%m-%d}",
    ]
    for row in rows[:EXPORT_TURNS]:
        unnamed = (row.intent or {}).get("type") in _UNNAMED
        speaker = names.get(row.character_id or "", "Dungeon Master")
        parts.append(f"## {row.sequence}." + ("" if unnamed else f" {_markdown_text(speaker)}"))
        if row.action_text:
            parts.append("\n".join(
                f"> {_markdown_text(line)}" for line in row.action_text.splitlines() or [""]
            ))
        if row.narrative:
            parts.append(_markdown_text(row.narrative))
        if row.log:
            parts.append("\n".join(f"- {_markdown_text(line)}" for line in row.log))
    if len(rows) > EXPORT_TURNS:
        parts.append(f"_The story continues: only the first {EXPORT_TURNS} turns fit in one file._")
    return "\n\n".join(parts) + "\n"
