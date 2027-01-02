import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Character, Snapshot } from "../api";
import { noticesFor } from "./Notifications";
import { Places } from "./Places";
import { RestPanel } from "./RestPanel";

const ada = { id: "c1", name: "Ada", hp: 9, max_hp: 9, status: "ok", hit_dice_remaining: 1 } as Character;
const bo = { ...ada, id: "c2", name: "Bo" } as Character;
const MINE = { kind: "underground", name: "the Old Mine" };
const INN = { kind: "settlement", name: "the Gilded Flagon" };
const TRIP = { kind: "travel", approach: "", place: "the Old Mine", proposed_by: "c1", plans: {} };
const table = (more: object = {}, dm_player_id: string | null = null) => ({
  session: { id: "s1", dm_player_id }, characters: [ada, bo], encounter: { enemies: [] },
  rest: null, place: { kind: "settlement", name: "Gilded Flagon" }, places: [INN, MINE], ...more,
}) as unknown as Snapshot;
const seat = { token: "t", playerId: "p1", isHost: false, disabled: false };

let calls: [string, string | undefined, unknown][];
beforeEach(() => {
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    calls.push([url, init.method, init.body ? JSON.parse(String(init.body)) : null]);
    return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const button = (name: string) => screen.queryByRole("button", { name }) as HTMLButtonElement | null;

test("a player suggests a trip, and not to where the party is", async () => {
  render(<Places {...seat} snapshot={table()} character={ada} />);
  expect(screen.getByText("you are here")).toBeTruthy();
  expect(button("Travel to the Gilded Flagon")).toBeNull();
  expect(button("Remove the Old Mine from the list")).toBeNull();
  await userEvent.click(button("Travel to the Old Mine")!);
  expect(calls).toEqual([["/api/session/s1/rest", "POST", { type: "travel", place: "the Old Mine" }]]);
});

test("no trip during a fight, a dying friend or another decision", () => {
  const { rerender } = render(<Places {...seat} character={ada}
    snapshot={table({ encounter: { enemies: [{ id: "g", hp: 3 }] } })} />);
  expect(button("Travel to the Old Mine")!.disabled).toBe(true);
  expect(screen.getByText("Not while enemies are near.")).toBeTruthy();
  rerender(<Places {...seat} character={ada}
    snapshot={table({ characters: [ada, { ...bo, status: "dying" }] })} />);
  expect(screen.getByText("Someone is dying.")).toBeTruthy();
  rerender(<Places {...seat} character={ada} snapshot={table({ rest: { ...TRIP, kind: "long" } })} />);
  expect(button("Travel to the Old Mine")!.disabled).toBe(true);
});

test("everyone answers in the same panel, not in the one for rests", async () => {
  const snapshot = table({ rest: { ...TRIP, plans: { c1: { ready: true } } } });
  const { container } = render(<Places {...seat} snapshot={snapshot} character={bo} />);
  expect(container.textContent).toContain("Ada: ready");
  expect(container.textContent).toContain("Bo: deciding");
  expect(button("Start now")).toBeNull();
  expect(button("Call it off")).toBeNull();
  await userEvent.click(button("I’m coming")!);
  expect(calls).toEqual([["/api/session/s1/rest/plan", "PUT", {}]]);
  expect(noticesFor(snapshot, "c2")[0]).toMatchObject({
    text: "Ada suggests travelling to the Old Mine. Your answer is needed.", panel: "Known places",
  });
  cleanup();
  render(<RestPanel snapshot={snapshot} token="t" character={bo} isHost={false} disabled={false} />);
  expect(button("Propose long rest")!.disabled).toBe(true);
  expect(screen.queryByText(/is being planned/)).toBeNull();
});

test("the host starts, calls off and removes after a question", async () => {
  const { rerender } = render(<Places {...seat} isHost snapshot={table({ rest: TRIP })} character={bo} />);
  await userEvent.click(button("Start now")!);
  await userEvent.click(button("Call it off")!);
  rerender(<Places {...seat} isHost snapshot={table()} character={bo} />);
  await userEvent.click(button("Remove the Old Mine from the list")!);
  expect(calls).toHaveLength(2);
  await userEvent.click(button("Remove")!);
  expect(calls).toEqual([
    ["/api/session/s1/rest/start", "POST", null],
    ["/api/session/s1/rest", "DELETE", null],
    ["/api/session/s1/places?name=the%20Old%20Mine", "DELETE", null],
  ]);
});

test("a human Dungeon Master moves the party, and players then cannot", async () => {
  const { rerender } = render(<Places {...seat} snapshot={table({}, "p1")} />);
  await userEvent.click(button("The party is at the Old Mine")!);
  expect(calls).toEqual([["/api/session/s1/place", "PATCH", MINE]]);
  expect(button("Remove the Old Mine from the list")).toBeTruthy();
  rerender(<Places {...seat} isHost snapshot={table({}, "p2")} character={ada} />);
  expect(screen.queryAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(["Open the map"]);
});

test("without places there is no panel", () => {
  const { container } = render(<Places {...seat} snapshot={table({ places: [] })} character={ada} />);
  expect(container.textContent).toBe("");
});

const MAPPED = [
  { ...INN, x: 0, y: 0, hours: 0 }, { ...MINE, x: 1.5, y: 1, hours: 5 },
];
const ROADS = [{ between: ["the Gilded Flagon", "the Old Mine"], hours: 5 }];

test("the map opens, and a place on it can be travelled to", async () => {
  render(<Places {...seat} character={ada} snapshot={table({ places: MAPPED, roads: ROADS })} />);
  await userEvent.click(button("Open the map")!);
  expect(screen.getByText("5 h")).toBeTruthy();
  expect(button("the Gilded Flagon, village or town, you are here")).toBeTruthy();
  expect(screen.queryByText("Correct the distances")).toBeNull();
  const mine = button("the Old Mine, underground")!;
  mine.focus();
  await userEvent.keyboard("{Enter}");
  expect(screen.getByText(/5 hours from here/)).toBeTruthy();
  await userEvent.tab();  // the next one is in the window, not back at its first button
  const dialog = within(screen.getByRole("dialog"));
  expect(document.activeElement).toBe(dialog.getByRole("button", { name: "Travel to the Old Mine" }));
  await userEvent.keyboard("{Enter}");
  expect(calls).toEqual([["/api/session/s1/rest", "POST", { type: "travel", place: "the Old Mine" }]]);
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("the host corrects a distance", async () => {
  render(<Places {...seat} isHost character={ada} snapshot={table({ places: MAPPED, roads: ROADS })} />);
  await userEvent.click(button("Open the map")!);
  await userEvent.click(screen.getByText("Correct the distances"));
  const hours = screen.getByLabelText("Hours from the Gilded Flagon to the Old Mine");
  await userEvent.clear(hours);
  await userEvent.type(hours, "9");
  await userEvent.click(button("Save")!);
  expect(calls).toEqual([["/api/session/s1/roads", "PUT",
    { between: ["the Gilded Flagon", "the Old Mine"], hours: 9 }]]);
});

test("old games without spots and a single place work too", () => {
  const { rerender } = render(<Places {...seat} character={ada} snapshot={table()} />);
  expect(button("Open the map")).toBeTruthy();
  rerender(<Places {...seat} character={ada} snapshot={table({ places: [INN] })} />);
  expect(button("Open the map")).toBeNull();
});

test("a trip says how long it takes", () => {
  const { container, rerender } = render(<Places {...seat} character={bo}
    snapshot={table({ rest: { ...TRIP, hours: 14 } })} />);
  expect(container.textContent).toContain("the Old Mine, about 14 hours, camping on the way.");
  rerender(<Places {...seat} character={bo} snapshot={table({ rest: { ...TRIP, hours: 0, teleport: true } })} />);
  expect(container.textContent).toContain("Magic may take the party to the Old Mine.");
});

test("the helm works only while it is worn and charged", async () => {
  const wearing = (more: object) => ({ ...ada, items: [{
    id: "h", name: "Helm of Teleportation", worn: true, charges: { left: 2 }, ...more }] }) as unknown as Character;
  const { rerender } = render(<Places {...seat} snapshot={table()} character={wearing({ worn: false })} />);
  expect(button("Teleport to the Old Mine")).toBeNull();
  rerender(<Places {...seat} snapshot={table()} character={wearing({ charges: { left: 0 } })} />);
  expect(button("Teleport to the Old Mine")).toBeNull();
  rerender(<Places {...seat} snapshot={table()} character={wearing({})} />);
  await userEvent.click(button("Teleport to the Old Mine")!);
  expect(calls[0][2]).toEqual({ type: "travel", place: "the Old Mine", teleport: true });
});
