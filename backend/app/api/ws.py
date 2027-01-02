"""WebSocket channel: the server pushes state; clients only authenticate and ping.

Actions still go through POST /api/action/submit_turn, so there is one validated
write path. Every snapshot carries a version; clients ignore older ones.
"""

import asyncio
import logging
from uuid import UUID

import anyio
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.game.turn_manager import GameError

logger = logging.getLogger("uvicorn.error")
router = APIRouter()

AUTH_TIMEOUT_SECONDS = 10
CLOSE_UNAUTHORIZED = 4401
CLOSE_REMOVED = 4403
CLOSE_TRY_AGAIN = 1013


async def _authenticate(websocket: WebSocket, session_id: str):
    try:
        message = await asyncio.wait_for(websocket.receive_json(), AUTH_TIMEOUT_SECONDS)
        token = message["token"] if message.get("type") == "auth" else None
    except (TimeoutError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None
    if not isinstance(token, str):
        return None
    player = await websocket.app.state.manager.authenticate(token)
    return player if player and player.session_id == session_id else None


@router.websocket("/api/ws/session/{session_id}")
async def session_socket(websocket: WebSocket, session_id: UUID) -> None:
    room = str(session_id)
    await websocket.accept()
    try:
        player = await _authenticate(websocket, room)
        if player is None:
            await websocket.close(CLOSE_UNAUTHORIZED)
            return
    except WebSocketDisconnect:
        return

    hub = websocket.app.state.hub
    # Subscribe before reading the snapshot so nothing published in between is lost.
    subscriber = hub.subscribe(room, player.id)

    async def push() -> None:
        # The player may have been removed between authenticating and subscribing.
        if await websocket.app.state.manager.player_removed(player.id):
            subscriber.removed.set()
            return
        try:
            state = await websocket.app.state.manager.snapshot(room, player.id)
        except GameError:  # removed while the snapshot was being prepared
            subscriber.removed.set()
            return
        await websocket.send_json({"type": "snapshot", "state": state})
        active = hub.active_turn(room)
        if active:
            await websocket.send_json({"type": "turn_started", "turn": active})
        clock = websocket.app.state.manager.turn_clock(room)
        if clock:
            await websocket.send_json({"type": "turn_clock", "clock": clock})
        question = websocket.app.state.manager.open_question(room)
        if question:
            await websocket.send_json({"type": "question", "question": question})
        hub.publish_presence(room)
        websocket.app.state.manager.presence_changed(room)
        while True:
            await websocket.send_json(await subscriber.queue.get())

    async def listen() -> None:
        while True:
            if await websocket.receive_text() == "ping":
                subscriber.send({"type": "pong"})

    async def run_until_first_exit(worker) -> None:
        try:
            await worker()
        except WebSocketDisconnect:
            pass
        except Exception:  # anything but a disconnect is a bug worth seeing
            logger.exception("Session socket failed")
        finally:
            group.cancel_scope.cancel()

    try:
        # An AnyIO task group keeps cancellation correct if the server cancels us.
        async with anyio.create_task_group() as group:
            for worker in (push, listen, subscriber.overflowed.wait, subscriber.removed.wait):
                group.start_soon(run_until_first_exit, worker)
    finally:
        hub.unsubscribe(room, subscriber)
        hub.publish_presence(room)
        websocket.app.state.manager.presence_changed(room)
    if subscriber.removed.is_set():
        await websocket.close(CLOSE_UNAUTHORIZED if subscriber.replaced else CLOSE_REMOVED)
    elif subscriber.overflowed.is_set():
        await websocket.close(CLOSE_TRY_AGAIN)
