"""Per-session ordering and event fan-out for a single backend process."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

MAX_PENDING_PER_SESSION = 24
MAX_PENDING_PER_PLAYER = 3
SUBSCRIBER_BUFFER = 100


class QueueFull(Exception):
    pass


@dataclass
class _Lane:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    pending: int = 0
    owners: dict[str, int] = field(default_factory=dict)


class SessionCoordinator:
    """Runs state changes for one session one at a time, in arrival order.

    asyncio.Lock wakes waiters first-in first-out, which makes each lane a queue.
    Different sessions never wait for each other.
    """

    def __init__(self) -> None:
        self._lanes: dict[str, _Lane] = {}

    @asynccontextmanager
    async def slot(self, session_id: str, owner: str = "") -> AsyncIterator[None]:
        lane = self._lanes.setdefault(session_id, _Lane())
        # One player cannot fill the queue and keep everyone else out.
        if lane.pending >= MAX_PENDING_PER_SESSION or (
            owner and lane.owners.get(owner, 0) >= MAX_PENDING_PER_PLAYER
        ):
            if lane.pending == 0:
                self._lanes.pop(session_id, None)
            raise QueueFull
        lane.pending += 1
        lane.owners[owner] = lane.owners.get(owner, 0) + 1
        try:
            async with lane.lock:
                yield
        finally:
            lane.pending -= 1
            lane.owners[owner] -= 1
            if lane.pending == 0:
                self._lanes.pop(session_id, None)


@dataclass(eq=False)
class Subscriber:
    player_id: str
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(SUBSCRIBER_BUFFER))
    overflowed: asyncio.Event = field(default_factory=asyncio.Event)
    removed: asyncio.Event = field(default_factory=asyncio.Event)
    replaced: bool = False  # signed out because the seat was taken elsewhere

    def send(self, message: dict) -> None:
        try:
            self.queue.put_nowait(message)
        except asyncio.QueueFull:
            self.overflowed.set()  # the socket is closed; the client reconnects and resyncs


class Hub:
    def __init__(self) -> None:
        self._rooms: dict[str, set[Subscriber]] = {}
        self._active: dict[str, dict] = {}

    def subscribe(self, session_id: str, player_id: str) -> Subscriber:
        subscriber = Subscriber(player_id)
        self._rooms.setdefault(session_id, set()).add(subscriber)
        return subscriber

    def unsubscribe(self, session_id: str, subscriber: Subscriber) -> None:
        room = self._rooms.get(session_id, set())
        room.discard(subscriber)
        if not room:
            self._rooms.pop(session_id, None)

    def remove_player(self, session_id: str, player_id: str) -> None:
        """Cut a player off at once: nothing published from now on reaches them."""
        for subscriber in list(self._rooms.get(session_id, set())):
            if subscriber.player_id == player_id:
                self.unsubscribe(session_id, subscriber)
                while not subscriber.queue.empty():
                    subscriber.queue.get_nowait()
                subscriber.removed.set()

    def sign_out(self, session_id: str, player_id: str) -> None:
        """Close a seat's open connections after its token has been replaced."""
        for subscriber in list(self._rooms.get(session_id, set())):
            if subscriber.player_id == player_id:
                self.unsubscribe(session_id, subscriber)
                subscriber.replaced = True
                subscriber.removed.set()

    def publish(self, session_id: str, message: dict) -> None:
        for subscriber in self._rooms.get(session_id, set()):
            subscriber.send(message)

    def publish_to(self, session_id: str, player_ids: set[str], message: dict) -> None:
        """Send to those seats only; everyone else in the room never receives it."""
        for subscriber in self._rooms.get(session_id, set()):
            if subscriber.player_id in player_ids:
                subscriber.send(message)

    def occupied(self, session_id: str) -> bool:
        return bool(self._rooms.get(session_id))

    def connected(self, session_id: str, player_id: str) -> bool:
        return any(s.player_id == player_id for s in self._rooms.get(session_id, set()))

    def publish_presence(self, session_id: str) -> None:
        online = sorted({s.player_id for s in self._rooms.get(session_id, set())})
        self.publish(session_id, {"type": "presence", "online": online})

    # The turn in progress is remembered so late joiners can see it.

    def turn_started(self, session_id: str, turn: dict) -> None:
        self._active[session_id] = turn
        self.publish(session_id, {"type": "turn_started", "turn": turn})

    def turn_draft(self, session_id: str, text: str) -> None:
        """The reply so far. Drafts are dropped for a client that is behind: the next one
        carries the whole text again, and it must not lose its connection over them."""
        turn = self._active.get(session_id)
        if turn is None:
            return
        self._active[session_id] = {**turn, "draft": text}
        message = {
            "type": "turn_draft", "client_action_id": turn["client_action_id"], "text": text,
        }
        for subscriber in self._rooms.get(session_id, set()):
            if subscriber.queue.qsize() < SUBSCRIBER_BUFFER // 2:
                subscriber.send(message)

    def turn_finished(self, session_id: str, error: str | None = None) -> None:
        turn = self._active.pop(session_id, None)
        if turn is None:
            return
        turn = {key: value for key, value in turn.items() if key != "draft"}
        if error:
            self.publish(session_id, {"type": "turn_failed", "turn": turn, "error": error})
        else:
            self.publish(session_id, {"type": "turn_finished", "turn": turn})

    def active_turn(self, session_id: str) -> dict | None:
        return self._active.get(session_id)
