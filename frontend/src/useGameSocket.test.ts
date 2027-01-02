import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Snapshot } from "./api";
import { useGameSocket } from "./useGameSocket";

class FakeSocket {
  static all: FakeSocket[] = [];
  sent: string[] = [];
  closed = false;
  onopen?: () => void;
  onmessage?: (event: { data: string }) => void;
  onclose?: (event: { code: number }) => void;
  constructor(readonly url: string) {
    FakeSocket.all.push(this);
  }
  send(data: string) {
    this.sent.push(data);
  }
  close() {
    this.closed = true;
  }
  receive(message: object) {
    act(() => this.onmessage?.({ data: JSON.stringify(message) }));
  }
  drop(code = 1006) {
    act(() => this.onclose?.({ code }));
  }
}

const snapshot = (version: number) => ({ type: "snapshot", state: { version } as Snapshot });
const turn = { client_action_id: "a", character_id: "c", action_text: "go" };

beforeEach(() => {
  FakeSocket.all = [];
  vi.useFakeTimers();
  vi.stubGlobal("WebSocket", FakeSocket);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("authenticates with the first message, keeping the token out of the URL", () => {
  renderHook(() => useGameSocket("s1", "secret"));
  const socket = FakeSocket.all[0];
  act(() => socket.onopen?.());
  expect(socket.url).toContain("/api/ws/session/s1");
  expect(socket.url).not.toContain("secret");
  expect(JSON.parse(socket.sent[0])).toEqual({ type: "auth", token: "secret" });
});

test("applies server snapshots and ignores stale ones", () => {
  const { result } = renderHook(() => useGameSocket("s1", "t"));
  const socket = FakeSocket.all[0];
  socket.receive(snapshot(5));
  socket.receive(snapshot(4));
  expect(result.current.snapshot?.version).toBe(5);
  expect(result.current.status).toBe("open");
});

test("tracks the turn in progress and its failure", () => {
  const { result } = renderHook(() => useGameSocket("s1", "t"));
  const socket = FakeSocket.all[0];
  socket.receive({ type: "turn_started", turn });
  expect(result.current.activeTurn).toEqual(turn);
  socket.receive({ type: "turn_failed", turn, error: "model offline" });
  expect(result.current.activeTurn).toBeNull();
  expect(result.current.failure).toBe("model offline");
});

test("reconnects with backoff and keeps the last confirmed state", () => {
  const { result } = renderHook(() => useGameSocket("s1", "t"));
  FakeSocket.all[0].receive(snapshot(1));
  FakeSocket.all[0].drop();
  expect(result.current.status).toBe("closed");
  expect(result.current.snapshot?.version).toBe(1);
  act(() => vi.advanceTimersByTime(500));
  expect(FakeSocket.all).toHaveLength(2);
  FakeSocket.all[1].drop();
  act(() => vi.advanceTimersByTime(999));
  expect(FakeSocket.all).toHaveLength(2);
  act(() => vi.advanceTimersByTime(1));
  expect(FakeSocket.all).toHaveLength(3);
});

test("does not retry a rejected token", () => {
  const { result } = renderHook(() => useGameSocket("s1", "t"));
  FakeSocket.all[0].drop(4401);
  act(() => vi.advanceTimersByTime(60_000));
  expect(result.current.status).toBe("unauthorized");
  expect(FakeSocket.all).toHaveLength(1);
});

test("stops for good when the host removes the player", () => {
  const { result } = renderHook(() => useGameSocket("s1", "t"));
  FakeSocket.all[0].drop(4403);
  act(() => vi.advanceTimersByTime(60_000));
  expect(result.current.status).toBe("removed");
  expect(FakeSocket.all).toHaveLength(1);
});

test("closes the socket on unmount without reconnecting", () => {
  const { unmount } = renderHook(() => useGameSocket("s1", "t"));
  unmount();
  FakeSocket.all[0].drop();
  act(() => vi.advanceTimersByTime(60_000));
  expect(FakeSocket.all[0].closed).toBe(true);
  expect(FakeSocket.all).toHaveLength(1);
});

test("a question lasts until it is settled or the connection drops", () => {
  const { result } = renderHook(() => useGameSocket("s1", "secret"));
  const socket = FakeSocket.all[0];
  act(() => socket.onopen?.());
  socket.receive(snapshot(1));
  socket.receive({ type: "question", question: { id: "q", left: 12 } });
  expect(result.current.question).toMatchObject({ id: "q", until: Date.now() + 12_000 });
  socket.receive({ type: "question", question: null });
  expect(result.current.question).toBeNull();
  socket.receive({ type: "question", question: { id: "r", left: 12 } });
  socket.drop();
  expect(result.current.question).toBeNull();
});
