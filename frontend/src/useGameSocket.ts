import { useEffect, useReducer } from "react";
import type { Snapshot } from "./api";

export interface ActiveTurn {
  client_action_id: string;
  character_id: string;
  action_text: string;
}

export type ServerMessage =
  | { type: "snapshot"; state: Snapshot }
  | { type: "presence"; online: string[] }
  | { type: "turn_started"; turn: ActiveTurn }
  | { type: "turn_finished"; turn: ActiveTurn }
  | { type: "turn_failed"; turn: ActiveTurn; error: string }
  | { type: "pong" };

export type ConnectionStatus = "connecting" | "open" | "closed" | "unauthorized" | "removed";

export interface GameState {
  status: ConnectionStatus;
  snapshot: Snapshot | null;
  online: string[];
  activeTurn: ActiveTurn | null;
  failure: string | null;
}

export const initialState: GameState = {
  status: "connecting",
  snapshot: null,
  online: [],
  activeTurn: null,
  failure: null,
};

type Action = ServerMessage | { type: "status"; status: ConnectionStatus };

export function gameReducer(state: GameState, action: Action): GameState {
  switch (action.type) {
    case "status":
      // The server resends any turn in progress after reconnecting.
      return {
        ...state,
        status: action.status,
        activeTurn: action.status === "open" ? state.activeTurn : null,
      };
    case "snapshot":
      if (state.snapshot && action.state.version < state.snapshot.version) return state;
      return { ...state, status: "open", snapshot: action.state };
    case "presence":
      return { ...state, online: action.online };
    case "turn_started":
      return { ...state, activeTurn: action.turn, failure: null };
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
        dispatch(message);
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
