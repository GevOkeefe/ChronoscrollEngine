"""Request bodies. Everything arriving from a browser is validated here."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.game.engine import Intent
from app.rules.creation import Choices
from app.rules.reactions import Mode

_PRINTABLE = r"^[^\x00-\x1f\x7f<>]+$"


def _text(max_length: int):
    return Annotated[str, StringConstraints(
        strip_whitespace=True, min_length=1, max_length=max_length, pattern=_PRINTABLE
    )]


Name = _text(40)


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewSession(_Body):
    title: _text(80)
    player_name: Name


class JoinSession(_Body):
    join_code: _text(12)
    player_name: Name


class ModelSelection(_Body):
    provider_id: _text(40)
    model_id: _text(200)


class ReplyLengthSelection(_Body):
    reply_length: Literal["short", "normal", "long"]


class EncountersSelection(_Body):
    encounters: Literal["off", "sometimes", "often"]


class PlaceSelection(_Body):
    kind: Literal[
        "settlement", "road", "forest", "underground", "ruins", "mountains", "swamp", "water",
        "desert", "snow",
    ]
    name: _text(40) | Literal[""] = ""  # from a human Dungeon Master only
    light: Literal["", "sun", "lit", "dark"] = ""  # "" leaves it as it is
    # The clock moves on to it; "" leaves it alone.
    time: Literal["", "dawn", "morning", "midday", "afternoon", "dusk", "night"] = ""


class RoadLength(_Body):
    """How far two known places are from each other."""

    between: tuple[_text(40), _text(40)]
    hours: int = Field(ge=1, le=72)


class LightSelection(_Body):
    lit: bool


class TurnTimerSelection(_Body):
    seconds: Literal[0, 60, 120, 300]


class JournalSwitch(_Body):
    on: bool


class CharacterCreate(Choices):
    """Rejects unknown fields, so ability scores cannot be sent at all."""

    name: Name


class RestPropose(_Body):
    type: Literal["short", "long", "flee", "surrender", "negotiate", "travel"]
    approach: Literal[
        "", "persuasion", "intimidation", "deception", "animal_handling"
    ] = ""
    place: _text(40) | Literal[""] = ""  # to travel to; the server looks it up in its list
    teleport: bool = False  # with the magic of the proposer's helm


class RestRespond(_Body):
    activity: Literal["sleep", "watch_1", "watch_2", "watch_3"] = "sleep"
    hit_dice: int = Field(default=0, ge=0, le=5)


class LevelUp(_Body):
    spells: list[_text(40)] = Field(default_factory=list, max_length=10)
    # Ability Score Improvement at 4th level: {"str": 2} or {"str": 1, "con": 1}.
    abilities: dict[
        Literal["str", "dex", "con", "int", "wis", "cha"], Annotated[int, Field(ge=1, le=2)]
    ] = Field(default_factory=dict, max_length=2)


class TakeLoot(_Body):
    what: _text(40)  # an item id, "gold" or "split-gold"


_MESSAGE = Annotated[str, StringConstraints(
    strip_whitespace=True, min_length=1, max_length=500,
    pattern=r"^[^\x00-\x08\x0b-\x1f\x7f]+$",
)]


class ChatMessage(_Body):
    # Called "message" so the request log redacts it: chat is between players.
    message: _MESSAGE


class Whisper(_Body):
    to_player_id: UUID
    message: _MESSAGE  # redacted in the request log, like chat


class DropItem(_Body):
    item_id: _text(40)
    quantity: int = Field(default=1, ge=1, le=999)


class WearItem(_Body):
    item_id: _text(40)
    worn: bool


class CopyScroll(_Body):
    item_id: _text(40)


class Summon(_Body):
    spell: _text(40)
    form: _text(40)
    name: Annotated[str, StringConstraints(
        strip_whitespace=True, max_length=40, pattern=r"^[^\x00-\x1f\x7f<>]*$"
    )] = ""


class AddCompanion(_Body):
    character_id: UUID
    creature: _text(40)
    name: Annotated[str, StringConstraints(
        strip_whitespace=True, max_length=40, pattern=r"^[^\x00-\x1f\x7f<>]*$"
    )] = ""


class CompanionCommand(_Body):
    action: Literal["attack", "help", "hold", "auto"]
    target_id: Annotated[str, StringConstraints(max_length=60)] = ""


class SetDm(_Body):
    player_id: UUID | None = None  # None hands the game back to the AI
    auto_monsters: bool = False


class DmNarration(_Body):
    text: Annotated[str, StringConstraints(
        strip_whitespace=True, min_length=1, max_length=4000,
        pattern=r"^[^\x00-\x08\x0b-\x1f\x7f]+$",
    )]
    turn_id: UUID | None = None  # the player's action being answered
    end_turn: bool = False


class Answer(_Body):
    """To a question in the middle of a turn: the key of an option, or "no"."""

    question_id: UUID
    answer: _text(40)


class DmAction(_Body):
    tool: Literal[
        "ability_check", "party_check", "spawn_enemy", "damage_character",
        "heal_character", "damage_enemy", "heal_enemy", "grant_item", "remove_item", "change_gold",
        "set_condition", "add_companion", "cure", "award_inspiration",
    ]
    args: dict[str, str | int | bool] = Field(max_length=8)


class DmMonster(_Body):
    enemy_id: Annotated[str, StringConstraints(min_length=1, max_length=60)]
    action: Literal["attack", "auto", "hold"]
    target_id: Annotated[str, StringConstraints(max_length=60)] = ""


class UseAbility(_Body):
    ability: _text(40)
    target_id: Annotated[str, StringConstraints(max_length=60)] = ""
    slot: int = Field(default=0, ge=0, le=3)
    amount: int = Field(default=0, ge=0, le=100)
    cure: bool = False  # Lay on Hands: end a disease or poison instead of healing


class SetReaction(_Body):
    """Whether the server takes a reaction by itself, asks, or never takes it."""

    reaction: _text(40)
    mode: Mode


class ChooseFeatures(_Body):
    feature: _text(40)
    picks: list[_text(40)] = Field(min_length=1, max_length=5)


class SwapFeature(_Body):
    kind: Literal["spell", "invocations"]
    out: _text(40)
    into: _text(40)


class QuickCast(_Body):
    # Left out with an item: a thief uses a potion.
    spell: Annotated[str, StringConstraints(max_length=40)] = ""
    slot_level: int = Field(default=0, ge=0, le=9)
    target_id: Annotated[str, StringConstraints(max_length=60)] = ""
    item: Annotated[str, StringConstraints(max_length=60)] = ""  # a scroll to read it from
    quickened: bool = False  # a sorcerer's Quickened Spell
    again: bool = False  # a spell cast before, such as Spiritual Weapon, strikes once more
    choice: Annotated[str, StringConstraints(max_length=40)] = ""


Username = Annotated[str, StringConstraints(
    strip_whitespace=True, min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$"
)]
NewPassword = Annotated[str, StringConstraints(min_length=8, max_length=128)]


class Registration(_Body):
    username: Username
    password: NewPassword


class Login(_Body):
    username: Username
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class PasswordChange(_Body):
    current_password: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    new_password: NewPassword


class SkipTurn(_Body):
    character_id: UUID  # whose turn the host means to skip


class DiceRoll(_Body):
    notation: Annotated[str, StringConstraints(min_length=1, max_length=60)]


class SubmitTurn(_Body):
    session_id: UUID
    character_id: UUID
    client_action_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{8,64}$")]
    action_text: Annotated[str, StringConstraints(
        strip_whitespace=True, min_length=1, max_length=1000, pattern=r"^[^\x00]+$"
    )]
    intent: Intent = Field(default_factory=Intent)
