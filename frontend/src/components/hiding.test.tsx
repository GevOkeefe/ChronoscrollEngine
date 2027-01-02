import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import type { Character, Enemy, Rules, Snapshot } from "../api";
import { ActionBar } from "./Adventure";
import { CombatStrip } from "./CombatStrip";
import { Companions } from "./Companions";
import { Encounter } from "./Encounter";
import { Sight } from "./Sight";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const goblin = (id: string, more: Partial<Enemy> = {}): Enemy => ({
  id, monster: "goblin", name: `Goblin ${id}`, armor_class: 15, hp: 7, max_hp: 7, ...more,
});
const hero = {
  id: "c1", name: "Ada", player_id: "p1", class_name: "fighter", level: 1, status: "ok", hp: 9, max_hp: 9,
  items: [], spells: [], feat_spells: [], spell_slots: {}, conditions: [], resources: [],
} as unknown as Character;
const rules = { skills: { perception: "wis", stealth: "dex" }, spells: {} } as unknown as Rules;

const fight = (...enemies: Enemy[]) => ({
  session: { id: "s1" },
  characters: [hero], players: [], turns: [], rest: null, spells: [],
  companions: [{
    id: "w", owner_id: "c1", monster: "wolf", creature: "Wolf", kind: "ally", name: "Fang",
    hp: 11, max_hp: 11, armor_class: 13, attacks: ["Bite"], can_attack: true, command: null,
  }],
  encounter: {
    enemies, round: 2, current: 0,
    order: [{ id: "c1", side: "party", initiative: 15 },
      ...enemies.map((e) => ({ id: e.id, side: "enemy", initiative: 3 }))],
  },
}) as unknown as Snapshot;

const bar = (snapshot: Snapshot) => render(
  <ActionBar seat={{ token: "t", playerId: "p1", sessionId: "s1", title: "x" }}
    rules={rules} snapshot={snapshot} character={hero} dmBusy={false} offline={false} />,
);
const options = (name: string) =>
  [...screen.getByLabelText<HTMLSelectElement>(name).options].map((o) => o.textContent);

test("a creature that hides cannot be chosen as a target", async () => {
  bar(fight(goblin("1", { out_of_sight: true }), goblin("2")));
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "attack");
  expect(options("Target")).toEqual(["Goblin 2"]);
});

test("with nobody in sight the bar points to the search, which is a Perception check", async () => {
  const sent: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) => {
    sent.push(JSON.parse(String(init?.body)));
    return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
  }));
  bar(fight(goblin("1", { out_of_sight: true })));
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "attack");
  expect(screen.getByText(/Nobody is in sight/)).toBeTruthy();
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "search");
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(sent[0]).toMatchObject({
    action_text: "I search for whoever is hiding.",
    intent: { type: "check", skill: "perception", save: false },
  });
});

test("there is nothing to search for while all are in sight", () => {
  bar(fight(goblin("1")));
  expect(options("Action type")).not.toContain("Search for hidden creatures");
});

test("companions get no orders against it", () => {
  render(<Companions snapshot={fight(goblin("1", { out_of_sight: true }), goblin("2"))} token="t"
    character={hero} rules={{ ...rules, summons: {}, allies: [] } as unknown as Rules}
    isHost={false} disabled={false} />);
  expect(options("Order for Fang")).toEqual(
    ["Acts on its own", "Hold back", "Attack Goblin 2", "Distract Goblin 2"]);
});

test("the page tells of bodies that are taken and of the Ethereal Plane", () => {
  const { rerender } = render(<Sight enemy={{ hp: 9, possesses: "c2" } as Enemy} />);
  expect(screen.getByText("in control of a friend").getAttribute("title")).toMatch(/not dying/);
  rerender(<Sight enemy={{ hp: 9, out_of_sight: true, ethereal: true } as Enemy} />);
  expect(screen.getByText("on the Ethereal Plane")).toBeTruthy();
  expect(screen.queryByText("out of sight")).toBeNull();
});

test("the fight says who is out of sight or invisible", () => {
  const snapshot = fight(
    goblin("1", { out_of_sight: true, invisible: true }), goblin("2", { invisible: true }),
    goblin("3"), goblin("4", { hp: 0, invisible: true }),
  );
  const { unmount } = render(<CombatStrip snapshot={snapshot} />);
  expect(screen.getAllByText("out of sight")).toHaveLength(1);
  expect(screen.getAllByText("invisible")).toHaveLength(1);
  unmount();
  render(<Encounter snapshot={snapshot} token="t" character={hero} isHost={false} disabled={false} />);
  expect(screen.getAllByText("out of sight")).toHaveLength(1);
  expect(screen.getAllByText("invisible")).toHaveLength(1);
});
