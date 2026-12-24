import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Snapshot } from "../api";
import { Journal } from "./Journal";

const table = (journal: object, journal_on = true) =>
  ({ session: { id: "s1", journal_on }, journal }) as unknown as Snapshot;
const EMPTY = { summary: "", people: [], places: [], quests: [] };
const WRITTEN = {
  summary: "They met Mira.",
  people: [{ name: "Mira & Co", note: "Owes a boat", done: false }], places: [],
  quests: [{ name: "Find the idol", note: "", done: true }],
};

let calls: [string, string | undefined, unknown][];
beforeEach(() => {
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    calls.push([url, init.method, init.body ? JSON.parse(String(init.body)) : null]);
    return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

test("players read the journal and can change nothing", () => {
  const { container } = render(<Journal snapshot={table(WRITTEN)} token="t" isHost={false} disabled={false} />);
  expect(container.textContent).toContain("They met Mira.");
  expect(container.textContent).toContain("Mira & Co: Owes a boat");
  expect(container.textContent).toContain("Find the idol (done)");
  expect(screen.queryByText("Places")).toBeNull(); // nothing there yet
  expect(container.querySelectorAll("button, input")).toHaveLength(0);
});

test("the host removes an entry after confirming", async () => {
  render(<Journal snapshot={table(WRITTEN)} token="t" isHost disabled={false} />);
  await userEvent.click(screen.getByRole("button", { name: "Remove Mira & Co from the journal" }));
  expect(calls).toEqual([]); // asks first
  await userEvent.click(screen.getByRole("button", { name: "Remove" }));
  await userEvent.click(screen.getByRole("button", { name: "Clear the journal summary" }));
  await userEvent.click(screen.getByRole("button", { name: "Clear" }));
  expect(calls).toEqual([
    ["/api/session/s1/journal/people?name=Mira%20%26%20Co", "DELETE", null],
    ["/api/session/s1/journal/summary", "DELETE", null],
  ]);
});

test("an empty or switched-off journal says so", () => {
  const { container, rerender } = render(<Journal snapshot={table(EMPTY)} token="t" isHost={false} disabled={false} />);
  expect(container.textContent).toContain("Nothing written yet");
  rerender(<Journal snapshot={table(EMPTY, false)} token="t" isHost={false} disabled={false} />);
  expect(container.textContent).toContain("switched off");
});
