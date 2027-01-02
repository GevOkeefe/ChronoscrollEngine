import { act, cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Character, Rules, Seat, Snapshot, Turn } from "../api";
import { ActionBar, NarrativeLog } from "./Adventure";
import { Ask, type Question } from "./Ask";
import { dmNoticesFor } from "./Notifications";
import { Party } from "./Party";

const zero = { str: 0, dex: 0, con: 0, int: 0, wis: 0, cha: 0 };
const ora = {
  id: "c1", player_id: "p1", name: "Ora", class_name: "sorcerer", class_label: "Sorcerer", level: 5,
  abilities: zero, hp: 20, max_hp: 20, spell_slots: { "1": { max: 4, used: 0 } }, conditions: [],
  status: "ok", feat_spells: [], feat_cast_used: false, effects: {}, talents: [], features: {},
  spells: ["fire_bolt", "burning_hands", "healing_word", "shield"],
  items: [
    { id: "i1", name: "Shortsword", item_type: "weapon", quantity: 1, properties: { ability: "str" } },
    { id: "i2", name: "Dagger", item_type: "weapon", quantity: 1, properties: { ability: "str" } },
  ],
  abilities_available: [{
    key: "off_hand", name: "Off-hand Attack", resource: "", action: "bonus", description: "Strike.",
    target: "enemy", needs_slot: false, needs_amount: false, fight_only: true,
  }],
} as unknown as Character;
const spell = (key: string, name: string, kind: string, extra: object = {}) =>
  ({ key, name, kind, level: 1, area: false, classes: ["sorcerer"], ...extra });
const rules = { skills: {}, masteries: {}, spells: {
  fire_bolt: spell("fire_bolt", "Fire Bolt", "attack", { level: 0 }),
  burning_hands: spell("burning_hands", "Burning Hands", "save", { area: true }),
  healing_word: spell("healing_word", "Healing Word", "heal", { bonus_action: true }),
  shield: spell("shield", "Shield", "boon", { aim: "self", reaction: true }),
} } as unknown as Rules;
const foe = (id: string, name: string) =>
  ({ id, monster: "goblin", name, armor_class: 15, hp: 7, max_hp: 7 });
const snapshot = (encounter: object = {}, turns: object[] = []) => ({
  session: { id: "s1", dm_player_id: "p2" }, spells: [], turns, rest: null,
  players: [{ id: "p1", display_name: "Kim", is_host: true }],
  characters: [ora, { ...ora, id: "c2", player_id: "p2", name: "Tor" }],
  encounter: {
    enemies: [foe("g1", "Goblin 1"), foe("g2", "Goblin 2")], current: 0, round: 1,
    order: [{ id: "c1", side: "party", initiative: 9 }], ...encounter,
  },
}) as unknown as Snapshot;
const seat = { token: "t", sessionId: "s1" } as unknown as Seat;

let calls: [string, Record<string, unknown>][];
beforeEach(() => {
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    calls.push([url, JSON.parse(String(init.body))]);
    return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
  }));
});
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); });

const bar = (encounter: object = {}) => render(
  <ActionBar seat={seat} rules={rules} snapshot={snapshot(encounter)} character={ora}
    dmBusy={false} offline={false} />);

test("after the action only bonus actions are offered, and the turn can be ended", async () => {
  bar({ acted: true, bonus_options: ["Off-hand Attack", "Healing Word"] });
  const marks = screen.getByRole("list", { name: "Left in this turn" });
  expect(marks.textContent).toBe("○ Action, used● Bonus action, available● Reaction, available");
  expect(screen.queryByLabelText("Action type")).toBeNull();
  expect(screen.queryByLabelText("Action description")).toBeNull();

  await userEvent.selectOptions(
    screen.getByLabelText("Target of Off-hand Attack as a bonus action"), "g2");
  await userEvent.click(screen.getByRole("button", { name: "Off-hand Attack" }));
  expect(calls.pop()).toEqual(["/api/character/abilities",
    { ability: "off_hand", target_id: "g2", slot: 0, amount: 0 }]);

  const spells = screen.getByLabelText("Spell") as HTMLSelectElement;
  expect([...spells.options].map((o) => o.text)).toEqual(["Healing Word"]);
  await userEvent.click(screen.getByRole("button", { name: "Cast (bonus action)" }));
  expect(calls.pop()![0]).toBe("/api/character/spells/quick");

  await userEvent.click(screen.getByRole("button", { name: "End turn" }));
  expect(calls.pop()).toEqual(["/api/action/submit_turn",
    expect.objectContaining({ action_text: "I end my turn.", intent: { type: "end" } })]);
});

test("without a spell to follow, only what the class can do is offered", () => {
  bar({ acted: true, bonus_options: ["Off-hand Attack"] });
  expect(screen.queryByLabelText("Bonus action")).toBeNull();
  expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(["Off-hand Attack", "End turn"]);
});

test("a blow or a spell is held back for a moment", async () => {
  bar();
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "ready");
  await userEvent.selectOptions(screen.getByLabelText("Whom to guard"), "c2");
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls.pop()![1]).toEqual(expect.objectContaining({
    action_text: "I hold back, ready to strike with my Shortsword.",
    intent: { type: "ready", trigger: "attacks", second_target_id: "c2", item: "Shortsword" },
  }));
  const held = screen.getByLabelText("What to do then") as HTMLSelectElement;
  expect([...held.options].map((o) => o.text)).toEqual([
    "Strike with Shortsword", "Strike with Dagger", "Strike with Unarmed",
    "Cast Fire Bolt", "Cast Burning Hands",
  ]);
  await userEvent.selectOptions(held, "Cast Burning Hands");
  await userEvent.selectOptions(screen.getByLabelText("What to wait for"), "casts");
  expect(screen.queryByLabelText("Whom to guard")).toBeNull();
  expect(screen.getByText(/The slot is spent now/)).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls.pop()![1].intent).toEqual(
    { type: "ready", trigger: "casts", spell: "burning_hands", slot_level: 1 });
});

const row = (id: string, intent: object, more: object = {}) => ({
  id, client_action_id: id, sequence: Number(id), character_id: "c1", action_text: "I strike.",
  intent, log: [], narrative: "", notices: [], provider_id: "x", model_id: "gemma", ...more,
}) as unknown as Turn;

test("the story of a turn stands once, under the dice of its parts", () => {
  const turns = [
    row("1", { type: "attack", untold: true }, { log: ["Ora hits Goblin 1"] }),
    row("2", { type: "end" }, { action_text: "I end my turn.", narrative: "Steel rings." }),
  ];
  const { rerender } = render(<NarrativeLog snapshot={snapshot({}, turns)} activeTurn={null} />);
  expect(screen.getByText("Ora hits Goblin 1")).toBeTruthy();
  expect(screen.getByText("Steel rings.")).toBeTruthy();
  expect(screen.queryByText(/Waiting for the Dungeon Master/)).toBeNull();
  expect(screen.queryByText("I end my turn.")).toBeNull();
  expect(dmNoticesFor(snapshot({}, turns))).toEqual([]);
  rerender(<NarrativeLog snapshot={snapshot({}, [row("3", { type: "free" })])} activeTurn={null} />);
  expect(screen.getByText(/Waiting for the Dungeon Master/)).toBeTruthy();
});

const asked = (): Question => ({
  id: "q1", player_id: "p1", character_id: "c1", character: "Ora", kind: "reaction",
  title: "Cast Shield", text: "Goblin 1 hits Ora: 15 against AC 13.", cost: "a spell slot",
  log: ["Goblin 1 attacks"], seconds: 20, left: 20, until: Date.now() + 20_000,
  options: [{ key: "1", label: "Cast it" }, { key: "no", label: "No" }],
});

test("a question shows what is at stake, and takes one answer", async () => {
  render(<Ask question={asked()} sessionId="s1" token="t" playerId="p1" isHost={false} />);
  const box = screen.getByRole("region", { name: "Cast Shield" });
  expect(document.activeElement).toBe(box);
  expect(within(box).getByRole("alert").textContent)
    .toBe("Cast Shield?Goblin 1 hits Ora: 15 against AC 13.Costs a spell slot");
  await userEvent.click(within(box).getByRole("button", { name: "Cast it" }));
  expect(calls).toEqual([["/api/session/s1/answer", { question_id: "q1", answer: "1" }]]);
});

test("the time left runs down", () => {
  vi.useFakeTimers();
  render(<Ask question={asked()} sessionId="s1" token="t" playerId="p1" isHost={false} />);
  act(() => { vi.advanceTimersByTime(5_000); });
  expect(screen.getByLabelText("Time left to decide").getAttribute("value")).toBe("15");
});

test("the others wait, and only the host can go on without an answer", async () => {
  const { rerender } = render(
    <Ask question={asked()} sessionId="s1" token="t" playerId="p2" isHost={false} />);
  expect(screen.getByRole("status").textContent).toContain("Waiting for Ora to decide: Cast Shield");
  expect(screen.queryByRole("button")).toBeNull();
  rerender(<Ask question={asked()} sessionId="s1" token="t" playerId="p2" isHost />);
  await userEvent.click(screen.getByRole("button", { name: "Don’t wait" }));
  expect(calls).toEqual([["/api/session/s1/answer", { question_id: "q1", answer: "no" }]]);
});

test("the party sees who holds inspiration", () => {
  const state = snapshot();
  state.characters[0] = { ...ora, heroic_inspiration: true };
  render(<Party snapshot={state} online={[]} token="t" isHost={false} disabled={false} />);
  expect(screen.getByText("Inspired")).toBeTruthy();
});
