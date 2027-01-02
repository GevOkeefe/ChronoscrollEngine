"""REST endpoints. They validate and authorize; GameTurnManager does the work."""

import hashlib
import json
from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app import schemas
from app.game.turn_manager import AuthPlayer, GameError, GameTurnManager
from app.rules.catalog import rules_catalog
from app.rules.creation import MAX_ROLL_SETS, Choices
from app.rules.dice import roll_dice
from app.rules.reference import reference_entry, reference_index

LOOPBACK = {"127.0.0.1", "::1", "localhost"}

router = APIRouter(prefix="/api")
_bearer = HTTPBearer(auto_error=False)


def get_manager(request: Request) -> GameTurnManager:
    return request.app.state.manager


Manager = Annotated[GameTurnManager, Depends(get_manager)]


async def get_player(
    request: Request,
    manager: Manager,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> AuthPlayer:
    player = await manager.authenticate(credentials.credentials) if credentials else None
    if player is None:
        raise GameError("Missing or invalid player token", 401)
    request.state.player_id = player.id  # picked up by the request log
    return player


Player = Annotated[AuthPlayer, Depends(get_player)]


async def _account_id(request: Request) -> str | None:
    """The logged-in account, if the browser sent one. Playing needs none."""
    token = request.headers.get("x-account-token")
    if not token:
        return None
    return (await request.app.state.accounts.identify(token)).id


def _same_session(player: AuthPlayer, session_id: UUID) -> None:
    if str(session_id) != player.session_id:
        raise GameError("You are not part of that game", 403)


def require_local_host(request: Request) -> None:
    """Only the machine running the server may start games, unless configured otherwise.

    New games spend the configured model's quota, so guests on the network may join
    but not create. The Host header check also stops DNS-rebinding pages.
    nginx overwrites X-Real-IP; the API itself listens on loopback only.
    """
    if request.app.state.settings.allow_remote_hosting:
        return
    peer = request.client.host if request.client else ""
    client_ip = request.headers.get("x-real-ip", peer)
    if client_ip not in LOOPBACK or request.url.hostname not in LOOPBACK:
        raise GameError(
            "New games can only be started from the host computer via localhost. "
            "Join with a code instead.", 403,
        )


@router.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@lru_cache(maxsize=1)
def _rules_payload() -> tuple[bytes, str]:
    """The rules never change while the server runs, so they are rendered and tagged once."""
    body = json.dumps(rules_catalog(), separators=(",", ":")).encode()
    return body, f'"{hashlib.sha256(body).hexdigest()[:16]}"'


@router.get("/rules")
async def rules(request: Request) -> Response:
    body, tag = _rules_payload()
    headers = {"ETag": tag, "Cache-Control": "no-cache"}  # always revalidated, then a 304
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


@router.get("/reference")
async def reference() -> list[dict]:
    """The rulebook's table of contents. Public, like /rules: it is the same for all."""
    return reference_index()


@router.get("/reference/{section}/{key}")
async def reference_page(section: str, key: str) -> dict:
    entry = reference_entry(section, key)
    if entry is None:
        raise GameError("No such rulebook entry", 404)
    return entry


# --- sessions ---------------------------------------------------------------

@router.post("/session/new", status_code=201, dependencies=[Depends(require_local_host)])
async def new_session(
    body: schemas.NewSession, request: Request, manager: Manager
) -> dict:
    account = await _account_id(request)
    return await manager.create_session(body.title, body.player_name, account)


@router.post("/session/join", status_code=201)
async def join_session(
    body: schemas.JoinSession, request: Request, manager: Manager
) -> dict:
    account = await _account_id(request)
    return await manager.join_session(body.join_code, body.player_name, account)


@router.get("/session/{session_id}")
async def get_session(session_id: UUID, player: Player, manager: Manager) -> dict:
    _same_session(player, session_id)
    state = await manager.snapshot(player.session_id, player.id)
    return {"player_id": player.id, "state": state}


@router.patch("/session/{session_id}/model")
async def set_model(
    session_id: UUID, body: schemas.ModelSelection, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.set_model(player, body.provider_id, body.model_id)


@router.get("/session/{session_id}/export")
async def export_story(session_id: UUID, player: Player, manager: Manager) -> dict:
    _same_session(player, session_id)
    return await manager.export_story(player)


@router.get("/session/{session_id}/turns")
async def earlier_turns(
    session_id: UUID, player: Player, manager: Manager,
    before: Annotated[int, Query(ge=1, le=10_000_000)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict:
    _same_session(player, session_id)
    return await manager.earlier_turns(player, before, limit)


@router.patch("/session/{session_id}/reply-length")
async def set_reply_length(
    session_id: UUID, body: schemas.ReplyLengthSelection, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.set_reply_length(player, body.reply_length)


@router.patch("/session/{session_id}/encounters")
async def set_encounters(
    session_id: UUID, body: schemas.EncountersSelection, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.set_encounters(player, body.encounters)


@router.patch("/session/{session_id}/place")
async def set_place(
    session_id: UUID, body: schemas.PlaceSelection, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.set_place(player, body.kind, body.name, body.light, body.time)


@router.put("/session/{session_id}/roads")
async def set_road(
    session_id: UUID, body: schemas.RoadLength, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.set_road(player, *body.between, body.hours)


@router.put("/session/{session_id}/light")
async def set_light(
    session_id: UUID, body: schemas.LightSelection, player: Player, manager: Manager
) -> dict:
    """Put out the party's light in the dark, or light it again."""
    _same_session(player, session_id)
    return await manager.set_light(player, body.lit)


@router.delete("/session/{session_id}/places")
async def forget_place(
    session_id: UUID, name: Annotated[str, Query(min_length=1, max_length=40)],
    player: Player, manager: Manager,
) -> dict:
    _same_session(player, session_id)
    return await manager.forget_place(player, name)


@router.patch("/session/{session_id}/turn-timer")
async def set_turn_timer(
    session_id: UUID, body: schemas.TurnTimerSelection, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.set_turn_timer(player, body.seconds)


@router.patch("/session/{session_id}/journal")
async def set_journal(
    session_id: UUID, body: schemas.JournalSwitch, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.set_journal(player, body.on)


@router.delete("/session/{session_id}/journal/{kind}")
async def remove_journal_entry(
    session_id: UUID, kind: Literal["summary", "people", "places", "quests"],
    player: Player, manager: Manager, name: Annotated[str, Query(max_length=80)] = "",
) -> dict:
    _same_session(player, session_id)
    return await manager.remove_journal_entry(player, kind, name)


@router.delete("/session/{session_id}/players/{player_id}")
async def remove_player(
    session_id: UUID, player_id: UUID, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.remove_player(player, str(player_id))


@router.post("/session/{session_id}/combat/nudge")
async def nudge(session_id: UUID, player: Player, manager: Manager) -> dict:
    _same_session(player, session_id)
    return await manager.nudge(player)


@router.post("/session/{session_id}/combat/skip")
async def skip_turn(
    session_id: UUID, body: schemas.SkipTurn, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.skip_turn(player, str(body.character_id))


@router.post("/session/{session_id}/loot/search")
async def search_loot(session_id: UUID, player: Player, manager: Manager) -> dict:
    _same_session(player, session_id)
    return await manager.search_loot(player)


@router.post("/session/{session_id}/loot/take")
async def take_loot(
    session_id: UUID, body: schemas.TakeLoot, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.take_loot(player, body.what)


@router.post("/session/{session_id}/dm")
async def set_dm(
    session_id: UUID, body: schemas.SetDm, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    dm = str(body.player_id) if body.player_id else None
    return await manager.set_dm(player, dm, body.auto_monsters)


@router.post("/session/{session_id}/turn/cancel")
async def cancel_turn(session_id: UUID, player: Player, manager: Manager) -> dict:
    _same_session(player, session_id)
    return await manager.cancel_turn(player)


@router.post("/session/{session_id}/answer")
async def answer(
    session_id: UUID, body: schemas.Answer, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.answer(player, str(body.question_id), body.answer)


@router.post("/session/{session_id}/dm/narrate")
async def dm_narrate(
    session_id: UUID, body: schemas.DmNarration, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    turn_id = str(body.turn_id) if body.turn_id else None
    return await manager.dm_narrate(player, body.text, turn_id, body.end_turn)


@router.post("/session/{session_id}/dm/act")
async def dm_act(
    session_id: UUID, body: schemas.DmAction, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.dm_act(player, body.tool, body.args)


@router.post("/session/{session_id}/dm/monster")
async def dm_monster(
    session_id: UUID, body: schemas.DmMonster, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.dm_monster(player, body.enemy_id, body.action, body.target_id)


@router.post("/session/{session_id}/whispers", status_code=201)
async def send_whisper(
    session_id: UUID, body: schemas.Whisper, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.send_whisper(player, str(body.to_player_id), body.message)


@router.get("/session/{session_id}/whispers")
async def whispers(session_id: UUID, player: Player, manager: Manager) -> list[dict]:
    _same_session(player, session_id)
    return await manager.whispers(player)


@router.post("/session/{session_id}/chat", status_code=201)
async def send_chat(
    session_id: UUID, body: schemas.ChatMessage, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.send_chat(player, body.message)


@router.post("/session/{session_id}/join-code")
async def new_join_code(session_id: UUID, player: Player, manager: Manager) -> dict:
    _same_session(player, session_id)
    return await manager.new_join_code(player)


@router.post("/character/abilities")
async def use_ability(body: schemas.UseAbility, player: Player, manager: Manager) -> dict:
    return await manager.use_ability(
        player, body.ability, body.target_id, body.slot, body.amount, body.cure
    )


@router.post("/character/spells/quick")
async def cast_quickly(body: schemas.QuickCast, player: Player, manager: Manager) -> dict:
    return await manager.cast_quickly(
        player, body.spell, body.slot_level, body.target_id, body.item, body.quickened,
        body.choice, body.again,
    )


@router.patch("/character/reactions")
async def set_reaction(body: schemas.SetReaction, player: Player, manager: Manager) -> dict:
    return await manager.set_reaction(player, body.reaction, body.mode)


@router.post("/character/features")
async def choose_features(body: schemas.ChooseFeatures, player: Player, manager: Manager) -> dict:
    return await manager.choose_features(player, body.feature, body.picks)


@router.post("/character/swap")
async def swap_feature(body: schemas.SwapFeature, player: Player, manager: Manager) -> dict:
    return await manager.swap_feature(player, body.kind, body.out, body.into)


@router.delete("/session/{session_id}/concentration")
async def stop_concentrating(session_id: UUID, player: Player, manager: Manager) -> dict:
    _same_session(player, session_id)
    return await manager.stop_concentrating(player)


@router.post("/character/items/drop")
async def drop_item(body: schemas.DropItem, player: Player, manager: Manager) -> dict:
    return await manager.drop_item(player, body.item_id, body.quantity)


@router.post("/character/items/wear")
async def wear_item(body: schemas.WearItem, player: Player, manager: Manager) -> dict:
    return await manager.wear_item(player, body.item_id, body.worn)


@router.post("/character/items/copy")
async def copy_scroll(body: schemas.CopyScroll, player: Player, manager: Manager) -> dict:
    return await manager.copy_scroll(player, body.item_id)


@router.post("/session/{session_id}/companions/summon")
async def summon_companion(
    session_id: UUID, body: schemas.Summon, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.summon(player, body.spell, body.form, body.name)


@router.post("/session/{session_id}/companions", status_code=201)
async def add_companion(
    session_id: UUID, body: schemas.AddCompanion, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.add_companion(
        player, str(body.character_id), body.creature, body.name
    )


@router.put("/session/{session_id}/companions/{companion_id}/command")
async def command_companion(
    session_id: UUID, companion_id: str, body: schemas.CompanionCommand,
    player: Player, manager: Manager,
) -> dict:
    _same_session(player, session_id)
    return await manager.command_companion(player, companion_id, body.action, body.target_id)


@router.delete("/session/{session_id}/companions/{companion_id}")
async def dismiss_companion(
    session_id: UUID, companion_id: str, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.dismiss_companion(player, companion_id)


@router.post("/character/level-up")
async def level_up(body: schemas.LevelUp, player: Player, manager: Manager) -> dict:
    return await manager.level_up(player, body.spells, dict(body.abilities))


@router.post("/character/retire")
async def retire_character(player: Player, manager: Manager) -> dict:
    return await manager.retire_character(player)


@router.get("/models")
async def list_models(player: Player, request: Request, manager: Manager) -> dict:
    manager.throttle(player, "models")  # every call asks each provider
    return {"providers": await request.app.state.registry.catalog()}


@router.post("/dice/roll")
async def dice_roll(body: schemas.DiceRoll, player: Player, manager: Manager) -> dict:
    manager.throttle(player, "dice")
    return roll_dice(body.notation).to_dict()


# --- characters -------------------------------------------------------------

@router.get("/character/rolls")
async def ability_rolls(player: Player, manager: Manager) -> dict:
    return {"sets": await manager.ability_rolls(player), "max": MAX_ROLL_SETS}


@router.post("/character/rolls", status_code=201)
async def roll_abilities(player: Player, manager: Manager) -> dict:
    return {"sets": await manager.roll_abilities(player), "max": MAX_ROLL_SETS}


@router.post("/character", status_code=201)
async def create_character(
    body: schemas.CharacterCreate, player: Player, manager: Manager
) -> dict:
    choices = Choices(**body.model_dump(exclude={"name"}))
    return await manager.create_character(player, body.name, choices)


@router.post("/character/preview")
async def preview_character(
    body: schemas.CharacterCreate, player: Player, manager: Manager
) -> dict:
    choices = Choices(**body.model_dump(exclude={"name"}))
    return await manager.preview_character(player, body.name, choices)


@router.get("/character/{character_id}")
async def get_character(character_id: UUID, player: Player, manager: Manager) -> dict:
    snapshot = await manager.snapshot(player.session_id, player.id)
    for character in snapshot["characters"]:
        if character["id"] == str(character_id):
            return character
    raise GameError("Character not found", 404)


# --- resting ----------------------------------------------------------------

@router.post("/session/{session_id}/rest", status_code=201)
async def propose_rest(
    session_id: UUID, body: schemas.RestPropose, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.propose_rest(player, body.type, body.approach, body.place, body.teleport)


@router.put("/session/{session_id}/rest/plan")
async def ready_for_rest(
    session_id: UUID, body: schemas.RestRespond, player: Player, manager: Manager
) -> dict:
    _same_session(player, session_id)
    return await manager.ready_for_rest(player, body.activity, body.hit_dice)


@router.post("/session/{session_id}/rest/start")
async def start_rest(session_id: UUID, player: Player, manager: Manager) -> dict:
    _same_session(player, session_id)
    return await manager.start_rest(player)


@router.delete("/session/{session_id}/rest")
async def cancel_rest(session_id: UUID, player: Player, manager: Manager) -> dict:
    _same_session(player, session_id)
    return await manager.cancel_rest(player)


# --- turns ------------------------------------------------------------------

@router.post("/action/submit_turn")
async def submit_turn(body: schemas.SubmitTurn, player: Player, manager: Manager) -> dict:
    _same_session(player, body.session_id)
    return await manager.submit_turn(
        player, str(body.character_id), body.client_action_id, body.action_text, body.intent
    )
