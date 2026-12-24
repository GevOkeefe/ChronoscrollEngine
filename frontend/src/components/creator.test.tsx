import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Rules } from "../api";
import { CharacterCreator } from "./CharacterCreator";
import { EMPTY_DRAFT, buildOf, suggestCart, suggestPicks } from "./creator/build";

const origin = { label: "", trait: "", skills: [], languages: [], extra_languages: 0, bonuses: {} };
const item = (key: string, name: string, item_type: string, cost_cp: number, properties = {}) =>
  ({ key, name, item_type, cost_cp, properties });
const spell = (key: string, level: number) =>
  ({ key, name: key, level, kind: "attack", area: false, classes: ["wizard"] });

const rules = {
  skills: { arcana: "int", athletics: "str", history: "int", insight: "wis", stealth: "dex" },
  max_level: 5, max_roll_sets: 3, budget_cp: 5000,
  classes: {
    fighter: {
      label: "Fighter", hit_die: 10, summary: "", skill_count: 1, skill_options: ["athletics", "insight"],
      armor: ["shield"], weapons: ["sword", "axe"], caster: "", cantrips: [0], prepared: [0],
      max_spell_level: [0, 0, 0, 0, 0], mastery_count: 1, languages: [],
      preset: {
        abilities: ["str", "con", "dex", "wis", "cha", "int"], skills: ["insight"], masteries: ["axe"],
        cantrips: [], spells: [], gear: { axe: 1, shield: 1 },
      },
    },
    wizard: {
      label: "Wizard", hit_die: 6, summary: "", skill_count: 1, skill_options: ["arcana", "history"],
      armor: [], weapons: ["sword"], caster: "full", cantrips: [1], prepared: [2],
      max_spell_level: [1, 1, 2, 2, 3], mastery_count: 0, languages: [],
      preset: {
        abilities: ["int", "con", "dex", "wis", "cha", "str"], skills: ["arcana"], masteries: [],
        cantrips: ["frost"], spells: ["sleep", "web"], gear: { shield: 1, sword: 9, axe: 1 },
      },
    },
  },
  subclasses: {
    champion: { key: "champion", label: "Champion", class_name: "fighter", feature: "", skills: [], spells: [] },
    evoker: { key: "evoker", label: "Evoker", class_name: "wizard", feature: "", skills: [], spells: [] },
  },
  races: { human: { ...origin, label: "Human", languages: ["common"], subraces: { plain: { ...origin, label: "Plain" } } } },
  backgrounds: { soldier: { label: "Soldier", skills: ["stealth"], extra_languages: 0, feature: "", feat: "tough" } },
  feats: { tough: { label: "Tough", description: "", spell_list: "", cantrips: 0, level_one_spells: 0, skill_picks: 0 } },
  feat_abilities: ["int"], languages: { common: "Common" }, secret_languages: [],
  alignments: { neutral_good: "Neutral good" }, masteries: { topple: "Knocks down" },
  shop: {
    sword: item("sword", "Sword", "weapon", 1500, { mastery: "topple", damage: "1d8" }),
    axe: item("axe", "Axe", "weapon", 1000, { mastery: "topple", damage: "1d8" }),
    shield: item("shield", "Shield", "armor", 1000, { armor: "shield" }),
    rope: item("rope", "Rope", "gear", 100),
  },
  spells: { frost: spell("frost", 0), spark: spell("spark", 0), shield: spell("shield", 1), sleep: spell("sleep", 1), web: spell("web", 2) },
} as unknown as Rules;

const calls: { url: string; method?: string; body: any }[] = []; // eslint-disable-line
let preview: () => Response;
const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });

beforeEach(() => {
  calls.length = 0;
  preview = () => json({ detail: "Not a legal choice" }, 422);
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    calls.push({ url, method: init.method, body: init.body ? JSON.parse(String(init.body)) : null });
    if (url.endsWith("/rolls")) return json({ sets: [[8, 15, 10, 13, 12, 14]] });
    return url.endsWith("/preview") ? preview() : json({});
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const click = (name: string | RegExp) => userEvent.click(screen.getByRole("button", { name }));
const open = async () => {
  render(<CharacterCreator rules={rules} token="t" />);
  await screen.findByRole("button", { name: /^Abilities complete/ }); // the saved rolls arrived
};
const creations = () => calls.filter((c) => c.url === "/api/character");

test("the suggestions lead to a character in five steps", async () => {
  await open();
  await userEvent.type(screen.getByLabelText("Character name"), "Ada{Enter}"); // Enter: next step
  expect(document.activeElement!.textContent).toBe("Step 2 of 5: Abilities");
  await click("Suggested for a Fighter");
  expect((screen.getByLabelText("STR roll") as HTMLSelectElement).value).toBe("1"); // the 15
  expect((screen.getByLabelText("INT roll") as HTMLSelectElement).value).toBe("0"); // the 8
  await click("Next: Choices");
  await click("Suggested for a Fighter");
  await click("Next: Equipment");
  await click("Suggested for a Fighter");
  expect(screen.getByText("In your pack: Axe, Shield.")).toBeTruthy();
  await click("Next: Review");
  expect(creations()).toEqual([]); // nothing is sent before the last button
  await click("Enter the adventure");
  expect(creations()).toEqual([{ url: "/api/character", method: "POST", body: {
    name: "Ada", level: 1, alignment: "neutral_good", gender: "",
    assignment: { str: 1, con: 5, dex: 3, wis: 4, cha: 2, int: 0 },
    purchases: [{ item: "axe", quantity: 1 }, { item: "shield", quantity: 1 }],
    race: "human", subrace: "plain", class_name: "fighter", subclass: "champion",
    background: "soldier", roll_set: 0, skills: ["insight"], languages: [], masteries: ["axe"],
    spells: [], feat_skills: [], feat_spells: [], feat_ability: "",
  } }]);
});

test("review lists what is missing, asks for no preview, and leads back", async () => {
  await open();
  await click(/^Review/);
  expect((screen.getByRole("button", { name: "Enter the adventure" }) as HTMLButtonElement).disabled).toBe(true);
  expect(calls.some((c) => c.url.endsWith("/preview"))).toBe(false);
  await click("class skills (Choices)");
  await userEvent.click(screen.getByRole("checkbox", { name: /Athletics/ }));
  await click(/^Identity/);
  await click(/^Choices 1 to choose/); // the pick survived; the mastery is still open
  expect((screen.getByRole("checkbox", { name: /Athletics/ }) as HTMLInputElement).checked).toBe(true);
});

test("a complete build is previewed by the server, and a refusal is shown", async () => {
  await open();
  await userEvent.type(screen.getByLabelText("Character name"), "Ada");
  await click(/^Choices/);
  await click("Suggested for a Fighter");
  await click(/^Review ready/);
  expect((await screen.findByRole("alert")).textContent).toBe("Not a legal choice");
  await waitFor(() => expect(calls.filter((c) => c.url.endsWith("/preview"))).toHaveLength(1));
  expect(creations()).toEqual([]);
});

test("the shop can be searched and filtered, and keeps the cart in sight", async () => {
  await open();
  await click(/^Equipment/);
  const stock = () => [...screen.getByRole("list", { name: "Shop" }).children]
    .map((li) => li.firstElementChild!.firstChild!.textContent!.trim());
  await click("Buy Rope");
  await userEvent.type(screen.getByLabelText("Search the shop"), "sw{Enter}");
  expect(stock()).toEqual(["Sword", "Rope"]);
  await userEvent.clear(screen.getByLabelText("Search the shop"));
  await userEvent.selectOptions(screen.getByLabelText("Show"), "armor");
  expect(stock()).toEqual(["Shield", "Rope"]);
});

test("suggestions respect the class, the level and the budget", () => {
  const wizard = { ...EMPTY_DRAFT, className: "wizard", picks: { skills: ["history"] } };
  const picks = suggestPicks(rules, wizard);
  expect(picks.skills).toEqual(["arcana"]);
  expect(picks.spells).toEqual(["sleep", "shield"]); // web is out of reach at level 1
  expect(buildOf(rules, { ...wizard, picks }).chosen.cantrips).toEqual(["frost"]);
  // No shield training, nine swords cost too much: only the axe is left.
  expect(suggestCart(rules, wizard)).toEqual({ axe: 1 });
});
