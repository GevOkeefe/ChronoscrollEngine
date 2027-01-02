import { useEffect, useReducer } from "react";
import { activeTurnId, api, type ChatMessage, type Snapshot, type Whisper } from "./api";
import type { Question } from "./components/Ask";
import type { TurnTime } from "./components/TurnClock";

export interface ActiveTurn {
  client_action_id: string;
  character_id: string;
  action_text: string;
  /** The reply so far, while the model is still writing it. The finished turn may differ. */
  draft?: string;
}

export type ServerMessage =
  | { type: "snapshot"; state: Snapshot }
  | { type: "presence"; online: string[] }
  | { type: "turn_started"; turn: ActiveTurn }
  | { type: "turn_draft"; client_action_id: string; text: string }
  | { type: "turn_finished"; turn: ActiveTurn }
  | { type: "turn_failed"; turn: ActiveTurn; error: string }
  | { type: "chat"; message: ChatMessage }
  | { type: "whisper"; message: Whisper }
  | { type: "nudge"; from: string; character: string }
  | { type: "turn_clock"; clock: TurnTime | null }
  | { type: "question"; question: Question | null }
  | { type: "pong" };

export type ConnectionStatus = "connecting" | "open" | "closed" | "unauthorized" | "removed";

export interface GameState {
  status: ConnectionStatus;
  snapshot: Snapshot | null;
  online: string[];
  activeTurn: ActiveTurn | null;
  failure: string | null;
  /** Kept apart from the snapshot, which every seat receives. */
  whispers: Whisper[];
  /** The last reminder that it is this seat's turn; count tells a new one from the last. */
  nudge: { from: string; count: number } | null;
  /** The time left for the turn that is up, if the host has set a limit. */
  clock: TurnTime | null;
  /** What a player has to decide before the turn goes on. */
  question: Question | null;
}

export const initialState: GameState = {
  status: "connecting",
  snapshot: null,
  online: [],
  activeTurn: null,
  failure: null,
  whispers: [],
  nudge: null,
  clock: null,
  question: null,
};

type Action =
  | ServerMessage
  | { type: "status"; status: ConnectionStatus }
  | { type: "whispers"; list: Whisper[] };

const SHOWN_MESSAGES = 100;

/** Both lists together, each message once, oldest first. */
function mergeChat<T extends { id: number }>(held: T[] = [], news: T[] = []): T[] {
  const byId = new Map([...held, ...news].map((m) => [m.id, m]));
  return [...byId.values()].sort((a, b) => a.id - b.id).slice(-SHOWN_MESSAGES);
}

const turnIn = (snapshot: Snapshot) => (snapshot.encounter ? activeTurnId(snapshot) : null);

export function gameReducer(state: GameState, action: Action): GameState {
  switch (action.type) {
    case "status":
      // The server resends any turn in progress after reconnecting.
      return {
        ...state,
        status: action.status,
        activeTurn: action.status === "open" ? state.activeTurn : null,
        clock: action.status === "open" ? state.clock : null,
        question: action.status === "open" ? state.question : null,
      };
    case "snapshot": {
      if (state.snapshot && action.state.version < state.snapshot.version) return state;
      // A snapshot read just before a message was sent must not make it disappear.
      const chat = mergeChat(state.snapshot?.chat, action.state.chat);
      // A nudge is about one turn; once the turn moves on it no longer applies.
      const moved = state.snapshot && turnIn(state.snapshot) !== turnIn(action.state);
      return {
        ...state, status: "open", snapshot: { ...action.state, chat },
        nudge: moved ? null : state.nudge,
      };
    }
    case "chat":
      if (!state.snapshot) return state; // the coming snapshot will include it
      return {
        ...state,
        snapshot: {
          ...state.snapshot,
          chat: mergeChat(state.snapshot.chat, [action.message]),
        },
      };
    case "whisper":
      return { ...state, whispers: mergeChat(state.whispers, [action.message]) };
    case "nudge":
      return { ...state, nudge: { from: action.from, count: (state.nudge?.count ?? 0) + 1 } };
    case "whispers":
      return { ...state, whispers: mergeChat(state.whispers, action.list) };
    case "presence":
      return { ...state, online: action.online };
    case "turn_started":
      return { ...state, activeTurn: action.turn, failure: null };
    case "turn_draft":
      // Meant for a turn that is no longer the one in progress: ignore it.
      if (state.activeTurn?.client_action_id !== action.client_action_id) return state;
      return { ...state, activeTurn: { ...state.activeTurn, draft: action.text } };
    case "turn_clock":
      return { ...state, clock: action.clock };
    case "question":
      return { ...state, question: action.question };
    case "turn_finished":
      return { ...state, activeTurn: null };
    case "turn_failed":
      return { ...state, activeTurn: null, failure: action.error };
    default:
      return state;
  }
}

const CLOSE_UNAUTHORIZED = 4401;
const CLOSE_REMOVED = 4403;
const PING_MS = 25_000;
const STALE_MS = 60_000;
const MAX_BACKOFF_MS = 8_000;

/**
 * Subscribes to a session. UI state changes only when the server says so:
 * there are no optimistic updates.
 */
export function useGameSocket(sessionId: string, token: string): GameState {
  const [state, dispatch] = useReducer(gameReducer, initialState);

  useEffect(() => {
    let socket: WebSocket;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let ping: ReturnType<typeof setInterval> | undefined;
    let backoff = 500;
    let disposed = false;

    const connect = () => {
      dispatch({ type: "status", status: "connecting" });
      const scheme = window.location.protocol === "https:" ? "wss" : "ws";
      socket = new WebSocket(`${scheme}://${window.location.host}/api/ws/session/${sessionId}`);
      let lastMessage = Date.now();
      // After each (re)connect, fetch this seat's whispers once: none may be missed.
      let fetchWhispers = true;

      socket.onopen = () => {
        socket.send(JSON.stringify({ type: "auth", token }));
        ping = setInterval(() => {
          if (Date.now() - lastMessage > STALE_MS) socket.close();
          else socket.send("ping");
        }, PING_MS);
      };
      socket.onmessage = (event: MessageEvent<string>) => {
        if (disposed) return;
        lastMessage = Date.now();
        const message = JSON.parse(event.data) as ServerMessage;
        if (message.type === "snapshot") backoff = 500;
        // Two computers' clocks may differ, so the server sends the seconds that are left.
        if (message.type === "turn_clock" && message.clock) {
          message.clock.until = Date.now() + message.clock.left * 1000;
        }
        if (message.type === "question" && message.question) {
          message.question.until = Date.now() + message.question.left * 1000;
        }
        dispatch(message);
        if (message.type === "snapshot" && fetchWhispers) {
          fetchWhispers = false;
          api<Whisper[]>(`/session/${sessionId}/whispers`, { token })
            .then((list) => { if (!disposed) dispatch({ type: "whispers", list }); })
            .catch(() => undefined); // the next reconnect tries again
        }
      };
      socket.onclose = (event: CloseEvent) => {
        clearInterval(ping);
        if (disposed) return;
        if (event.code === CLOSE_UNAUTHORIZED) {
          dispatch({ type: "status", status: "unauthorized" });
          return;
        }
        if (event.code === CLOSE_REMOVED) {
          dispatch({ type: "status", status: "removed" });
          return;
        }
        dispatch({ type: "status", status: "closed" });
        retry = setTimeout(connect, backoff);
        backoff = Math.min(backoff * 2, MAX_BACKOFF_MS);
      };
    };

    connect();
    return () => {
      disposed = true;
      clearTimeout(retry);
      clearInterval(ping);
      socket.close();
    };
  }, [sessionId, token]);

  return state;
}
