import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Character, Rules, Seat, Snapshot } from "../api";
import { ActionBar } from "./Adventure";
import { CharacterSheet } from "./CharacterSheet";
import { FeatureChoices } from "./FeatureChoices";
import { Swaps } from "./Swaps";
import { noticesFor } from "./Notifications";

const zero = { str: 0, dex: 0, con: 0, int: 0, wis: 0, cha: 0 };
const ora = {
  id: "c1", player_id: "p1", name: "Ora", class_name: "sorcerer", class_label: "Sorcerer", level: 5,
  abilities: zero, modifiers: zero, saving_throws: zero, skills: {}, proficient_skills: [],
  proficiency_bonus: 3, hp: 20, max_hp: 20, temp_hp: 0, armor_class: 13, hit_die: 6,
  hit_dice_remaining: 5, spell_slots: { "1": { max: 4, used: 0 } }, conditions: [], status: "ok",
  death_successes: 0, death_failures: 0, language_labels: [], traits: [], masteries: [],
  gold_cp: 0, caster: "full", feat_spells: [], feat_cast_used: false, xp: 0, next_level_xp: null,
  level_up: null, effects: {}, spells: [], talents: [], choices: [], features: {},
  items: [
    { id: "i1", name: "Greataxe", item_type: "weapon", quantity: 1, properties: { ability: "str" } },
    { id: "i2", name: "Longbow", item_type: "weapon", quantity: 1, properties: { ability: "dex" } },
    { id: "i3", name: "Potion of Healing", item_type: "potion", quantity: 1, properties: {} },
  ],
} as unknown as Character;
const spell = (key: string, name: string, kind: string, extra: object = {}) =>
  ({ key, name, kind, level: 1, area: false, classes: ["sorcerer"], ...extra });
const rules = { skills: {}, masteries: {}, spells: {
  fire_bolt: spell("fire_bolt", "Fire Bolt", "attack", { level: 0 }),
  burning_hands: spell("burning_hands", "Burning Hands", "save", { area: true }),
  mage_armor: spell("mage_armor", "Mage Armor", "boon", { aim: "ally", effect: "AC 13" }),
} } as unknown as Rules;
const foe = (id: string, name: string) =>
  ({ id, monster: "goblin", name, armor_class: 15, hp: 7, max_hp: 7 });
const snapshot = (me: Character, fight = true) => ({
  session: { id: "s1" }, spells: [], turns: [], rest: null,
  players: [{ id: "p1", display_name: "Kim", is_host: true }],
  characters: [me, { ...me, id: "c2", player_id: "p2", name: "Tor" }],
  encounter: fight ? {
    enemies: [foe("g1", "Goblin 1"), foe("g2", "Goblin 2")], current: 0, round: 1,
    order: [{ id: "c1", side: "party", initiative: 9 }],
  } : { enemies: [] },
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
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const bar = (me: Partial<Character>, kind: "attack" | "cast" | "use_item", choice = {}) => {
  const who = { ...ora, ...me } as Character;
  render(<ActionBar seat={seat} rules={rules} snapshot={snapshot(who)} character={who}
    dmBusy={false} offline={false} shortcut={{ n: 1, kind, choice }} />);
};
const pool = (key: string, left: number) =>
  ({ resources: [{ key, name: key, recharge: "long", points: true, max: 5, left }] });

const style = {
  key: "style", label: "Fighting Style", about: "How you fight.", count: 1,
  options: [
    { key: "archery", label: "Archery", text: "+2 to hit." },
    { key: "defense", label: "Defense", text: "+1 Armor Class." },
  ],
};
const expertise = {
  key: "expertise", label: "Expertise", about: "Twice the bonus.", count: 2,
  options: ["stealth", "arcana", "insight"].map((key) => ({ key, label: key, text: "" })),
};

test("one choice at a time, explained, and sent when it is complete", async () => {
  const me = { ...ora, choices: [style, expertise] } as unknown as Character;
  const { rerender } = render(<FeatureChoices character={me} token="t" disabled={false} />);
  expect(screen.getByText(/2 to go/)).toBeTruthy();
  expect(screen.getByText(/\+2 to hit\./)).toBeTruthy();
  const button = screen.getByRole("button", { name: "Choose for good" }) as HTMLButtonElement;
  expect(button.disabled).toBe(true);
  await userEvent.click(screen.getByLabelText(/Archery/));
  await userEvent.click(screen.getByLabelText(/Defense/)); // takes the first one's place
  await userEvent.click(button);
  expect(calls).toEqual([["/api/character/features", { feature: "style", picks: ["defense"] }]]);

  rerender(<FeatureChoices character={{ ...me, choices: [expertise] } as unknown as Character}
    token="t" disabled={false} />);
  await userEvent.click(screen.getByLabelText("stealth"));
  expect(button.disabled).toBe(true);
  await userEvent.click(screen.getByLabelText("arcana"));
  expect((screen.getByLabelText("insight") as HTMLInputElement).disabled).toBe(true);
  await userEvent.click(button);
  expect(calls[1][1]).toEqual({ feature: "expertise", picks: ["stealth", "arcana"] });
});

test("nothing to choose shows nothing, and a fight closes the choice", () => {
  const { container, rerender } = render(
    <FeatureChoices character={ora} token="t" disabled={false} />);
  expect(container.innerHTML).toBe("");
  const me = { ...ora, choices: [style] } as unknown as Character;
  rerender(<FeatureChoices character={me} token="t" disabled />);
  expect(screen.getByText(/Finish the fight first/)).toBeTruthy();
  expect(noticesFor(snapshot(me, false), "c1").map((n) => n.panel)).toContain("Choose your features");
  expect(noticesFor(snapshot(me, true), "c1").map((n) => n.id)).not.toContain("features");
});

test("Reckless Attack and Stunning Strike are offered to those who have them, for melee", async () => {
  bar({ talents: ["reckless", "stunning_strike"], ...pool("ki", 2) } as never, "attack");
  await userEvent.selectOptions(screen.getByLabelText("Reckless Attack"), "yes");
  await userEvent.selectOptions(screen.getByLabelText("Stunning Strike"), "yes");
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls[0][1].intent).toEqual({
    type: "attack", target_id: "g1", item: "Greataxe", reckless: true, stunning: true,
  });
  await userEvent.selectOptions(screen.getByLabelText("Weapon"), "Longbow");
  expect(screen.queryByLabelText("Reckless Attack")).toBeNull();
  cleanup();
  bar({}, "attack");
  expect(screen.queryByLabelText("Reckless Attack")).toBeNull();
});

const metamagic = { features: { metamagic: ["empowered", "heightened", "quickened", "twinned"] } };

test("metamagic offers what fits the spell and can be paid", async () => {
  bar({ spells: ["fire_bolt", "burning_hands"], ...metamagic, ...pool("sorcery", 2) } as never,
    "cast", { spell: "fire_bolt" });
  const options = () => Array.from(
    (screen.getByLabelText("Metamagic") as HTMLSelectElement).options).map((o) => o.value);
  expect(options()).toEqual(["", "empowered", "quickened", "twinned"]);
  await userEvent.selectOptions(screen.getByLabelText("Metamagic"), "twinned");
  expect((screen.getByLabelText("Second target") as HTMLSelectElement).value).toBe("g2");
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls[0][1].intent).toMatchObject({
    spell: "fire_bolt", target_id: "g1", metamagic: "twinned", second_target_id: "g2",
  });
  await userEvent.selectOptions(screen.getByLabelText("Spell"), "burning_hands");
  expect(options()).toEqual(["", "empowered", "quickened"]); // it has no single target
  await userEvent.selectOptions(screen.getByLabelText("Metamagic"), "quickened");
  await userEvent.click(screen.getByRole("button", { name: "Cast (bonus action)" }));
  expect(calls[1]).toEqual(["/api/character/spells/quick", {
    spell: "burning_hands", slot_level: 1, target_id: "", quickened: true,
  }]);
});

test("a spell at will needs no slot and goes to its caster", async () => {
  bar({ at_will: ["mage_armor"], spell_slots: {} } as never, "cast");
  expect((screen.getByLabelText("Spell slot") as HTMLSelectElement).textContent).toBe("At will");
  expect(screen.getByText("On yourself")).toBeTruthy();
  expect(screen.queryByLabelText("Target")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls[0][1].intent).toEqual({ type: "cast", spell: "mage_armor", slot_level: 0 });
});

test("Fast Hands use a potion as a bonus action", async () => {
  bar({ talents: ["fast_hands"] } as never, "use_item");
  await userEvent.selectOptions(screen.getByLabelText("Fast Hands"), "bonus");
  await userEvent.click(screen.getByRole("button", { name: "Use (bonus action)" }));
  expect(calls[0]).toEqual(["/api/character/spells/quick", {
    slot_level: 0, target_id: "c1", item: "Potion of Healing",
  }]);
});

test("the sheet uses abilities that cost nothing, and has the Cutting Words switch", async () => {
  const onUse = vi.fn();
  const onAutoCuttingWords = vi.fn();
  render(<CharacterSheet
    character={{
      ...ora, class_name: "bard", subclass: "lore", effects: { exhausted: "2", sacred: "3" },
      abilities_available: [{
        key: "hide", name: "Hide", resource: "", action: "bonus", description: "Out of sight.",
        target: "", needs_slot: false, needs_amount: false, fight_only: true,
      }],
    } as unknown as Character}
    rules={rules} onAutoCuttingWords={onAutoCuttingWords}
    play={{ characters: [ora], enemies: [{ id: "g1", name: "Goblin" }], disabled: false, onUse }} />);
  expect(screen.getByText("Exhausted (level 2)")).toBeTruthy();
  expect(screen.getByText("Sacred weapon (+3 to hit)")).toBeTruthy();
  await userEvent.click(screen.getByRole("tab", { name: "Combat" }));
  await userEvent.click(screen.getByRole("button", { name: "Use Hide" }));
  expect(onUse).toHaveBeenCalledWith(expect.objectContaining({ ability: "hide" }));
  await userEvent.click(screen.getByLabelText(/Use Cutting Words/));
  expect(onAutoCuttingWords).toHaveBeenCalledWith(true);
});

test("a monk decides whether ki goes into throwing missiles back", async () => {
  const onAutoThrowBack = vi.fn();
  const monk = (level: number) => (
    <CharacterSheet character={{ ...ora, class_name: "monk", level } as unknown as Character}
      rules={rules} onAutoThrowBack={onAutoThrowBack}
      play={{ characters: [ora], enemies: [], disabled: false, onUse: vi.fn() }} />);
  const { rerender } = render(monk(2));
  await userEvent.click(screen.getByRole("tab", { name: "Combat" }));
  expect(screen.queryByLabelText(/Throw a caught missile back/)).toBeNull();
  rerender(monk(3));
  await userEvent.click(screen.getByLabelText(/Throw a caught missile back/));
  expect(onAutoThrowBack).toHaveBeenCalledWith(true);
});

const swaps = [
  { key: "spell", out: [{ key: "burning_hands" }], into: [{ key: "mage_armor" }] },
  { key: "invocations", out: [{ key: "devils_sight", label: "Devil's Sight", text: "" }],
    into: [{ key: "thief_of_five_fates", label: "Thief of Five Fates", text: "Bane once a day." }] },
];

test("a spell and an invocation are swapped, each on its own", async () => {
  const me = { ...ora, swaps } as unknown as Character;
  const { container, rerender } = render(
    <Swaps character={me} rules={rules} token="t" disabled={false} />);
  await userEvent.click(screen.getByText("Swap a spell"));
  const [spellButton, otherButton] = screen.getAllByRole("button", { name: "Swap", hidden: true });
  expect((spellButton as HTMLButtonElement).disabled).toBe(true);
  const [out] = screen.getAllByLabelText("Give up");
  const [into, other] = screen.getAllByLabelText("Learn instead");
  await userEvent.selectOptions(out, screen.getByText("Burning Hands (level 1)"));
  await userEvent.selectOptions(into, "mage_armor");
  expect(screen.getByText("AC 13")).toBeTruthy();
  await userEvent.click(spellButton);
  expect(calls).toEqual([["/api/character/swap",
    { kind: "spell", out: "burning_hands", into: "mage_armor" }]]);
  await userEvent.selectOptions(other, "Thief of Five Fates");
  expect(screen.getByText("Bane once a day.")).toBeTruthy();
  expect((otherButton as HTMLButtonElement).disabled).toBe(true); // nothing given up yet

  rerender(<Swaps character={me} rules={rules} token="t" disabled />);
  expect(screen.getAllByText("Finish the fight first.")).toHaveLength(2);
  rerender(<Swaps character={{ ...me, swaps: [] }} rules={rules} token="t" disabled={false} />);
  expect(container.innerHTML).toBe("");
});

test("a spell of an invocation is offered while it can be cast, and takes a slot", async () => {
  bar({ daily_spells: ["burning_hands"] } as never, "cast");
  expect((screen.getByLabelText("Spell slot") as HTMLSelectElement).textContent)
    .toBe("Level 1 slot");
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls[0][1].intent).toMatchObject({ spell: "burning_hands", slot_level: 1 });
  cleanup();
  render(<CharacterSheet character={{ ...ora, daily_spells: ["burning_hands"] } as Character}
    rules={rules} />);
  expect(screen.getByText("once a day")).toBeTruthy();
});

test("the sheet and the check form speak of sneaking", async () => {
  const { rerender } = render(<CharacterSheet character={ora} rules={rules} sneaking />);
  expect(screen.getByText("Sneaking")).toBeTruthy();
  rerender(<CharacterSheet character={ora} rules={rules} />);
  expect(screen.queryByText("Sneaking")).toBeNull();
  cleanup();
  const skilled = { ...rules, skills: { stealth: "dex", athletics: "str" } } as Rules;
  for (const fight of [false, true]) {
    render(<ActionBar seat={{ token: "t", playerId: "p1", sessionId: "s1", title: "x" } as Seat}
      rules={skilled} snapshot={snapshot(ora, fight)} character={ora} dmBusy={false} offline={false} />);
    await userEvent.selectOptions(screen.getByLabelText("Action type"), "check");
    await userEvent.selectOptions(screen.getByLabelText("Skill"), "stealth");
    expect(Boolean(screen.queryByText(/Creatures you meet next/))).toBe(!fight);
    cleanup();
  }
});
