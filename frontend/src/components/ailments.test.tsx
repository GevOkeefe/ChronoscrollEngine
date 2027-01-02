import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import * as api from "../api";
import type { Affliction, Character, ClassAbility, Rules, Seat, Snapshot } from "../api";
import { ActionBar } from "./Adventure";
import { CharacterSheet } from "./CharacterSheet";

const rules = {
  abilities: ["str", "wis"], skills: { medicine: "wis" }, spells: {}, conditions: [],
} as unknown as Rules;

const zero = { str: 0, dex: 0, con: 0, int: 0, wis: 0, cha: 0 };
const mira = {
  id: "c1", name: "Mira", status: "ok", hp: 14, max_hp: 20, temp_hp: 0, armor_class: 17, level: 5,
  class_name: "paladin", class_label: "Paladin", subclass_label: "Devotion", race_label: "Elf",
  subrace_label: "High", background_label: "Acolyte", alignment_label: "Neutral",
  spells: [], feat_spells: [], spell_slots: {}, spellcasting: null, items: [], conditions: [],
  effects: {}, abilities: zero, modifiers: zero, saving_throws: zero, skills: {},
  proficient_skills: [], proficiency_bonus: 3, hit_die: 10, hit_dice_remaining: 5, traits: [],
  death_successes: 0, death_failures: 0, language_labels: [], masteries: [], gold_cp: 0,
  feat_cast_used: false, xp: 0, next_level_xp: 300, level_up: null, resources: [
    { key: "lay_on_hands", name: "Lay on Hands", left: 7, max: 25, recharge: "long", points: true },
  ],
} as unknown as Character;
const bo = { ...mira, id: "c2", name: "Bo" } as Character;

const harm = (over: Partial<Affliction>): Affliction => ({
  target_id: "c1", source: "Foe", conditions: [], ability: "", dc: 12, escape_dc: 0,
  lasts: "fight", ...over,
});

const calls: unknown[] = [];
beforeEach(() => {
  calls.length = 0;
  vi.spyOn(api, "api").mockImplementation(async (_path, options) => {
    calls.push((options as { body: unknown }).body);
    return {} as never;
  });
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

test("the sheet names each harm, what it does and what ends it", () => {
  render(<CharacterSheet rules={rules}
    character={{ ...mira, effects: { drained: "9", weakened: "2", unhealing: "all" } } as Character}
    afflictions={[
      harm({ harm: "drain", name: "drained life", source: "Wight", drained: 9, lasts: "day" }),
      harm({ harm: "weaken", name: "drained strength", source: "Shadow", weakened: 2, lasts: "hour" }),
      harm({ harm: "curse", name: "mummy rot", source: "Mummy", unhealing: "all", lasts: "cured" }),
      harm({ harm: "disease", name: "disease", source: "Rat", unhealing: "natural", lasts: "cured" }),
      harm({ harm: "wound", name: "infernal wound", source: "Devil", dice: "2d10" }),
      harm({ harm: "stone", name: "turning to stone", source: "Basilisk", ability: "con", lasts: "day" }),
      harm({ harm: "stone", name: "turning to stone", source: "Gorgon", conditions: ["petrified"], lasts: "day" }),
      harm({ harm: "curse", name: "intoxicating curse", source: "Lamia", hinders: true, lasts: "hour" }),
    ]} />);
  expect(screen.getByTestId("hp").textContent).toContain("14 / 20 HP (maximum lowered by 9)");
  for (const line of [
    "Drained life from Wight. Maximum HP lowered by 9. Until a long rest.",
    "Drained strength from Shadow. Strength lowered by 2. Until a rest.",
    "Mummy rot from Mummy. No healing. Remove Curse, or a CON save (DC 12) each long rest.",
    "Disease from Rat. Only magic heals. Lesser Restoration, or a CON save (DC 12) each long rest.",
    "Infernal wound from Devil. Costs 2d10 HP each turn. Stanch it with a Medicine check (DC 12), or by healing magic.",
    "Turning to stone from Basilisk. A CON save after your next turn decides.",
    "Petrified from Gorgon. Until a long rest.",
    "Intoxicating curse from Lamia. Disadvantage on checks and Wisdom saves. Until a rest.",
  ]) expect(screen.getByText(line)).toBeTruthy();
  expect(screen.queryByText("Drained")).toBeNull();
  expect(screen.queryByText("Unhealing")).toBeNull();
});

const bar = (character: Character, afflictions: Affliction[]) => render(
  <ActionBar seat={{ sessionId: "s1", token: "t" } as unknown as Seat} rules={rules} character={character}
    dmBusy={false} offline={false} shortcut={null}
    snapshot={{
      characters: [mira, bo],
      encounter: { enemies: [], order: [], current: 0, round: 0, afflictions },
    } as unknown as Snapshot} />);

test("a wound can be stanched, by its owner or another, only while there is one", async () => {
  bar(mira, []);
  expect(screen.queryByRole("option", { name: "Stanch the wound" })).toBeNull();
  cleanup();
  bar(mira, [harm({ harm: "wound", dice: "1d10", target_id: "c2" })]);
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "Stanch the wound");
  expect(screen.getAllByRole("option", { name: "Bo" })).toHaveLength(1);
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls[0]).toMatchObject({
    intent: { type: "stanch", target_id: "c2" }, action_text: "I press down on the wound of Bo.",
  });
});

test("a web can be cut with what does cut, by its victim or a friend", async () => {
  const web = harm({ conditions: ["restrained"], escape_dc: 12, clings: true, target_id: "c2" });
  bar(mira, [web]);
  expect(screen.queryByRole("option", { name: "Cut the web" })).toBeNull();
  cleanup();
  const armed = {
    ...mira, web_cutters: [{ name: "Longsword", item: "i1" }, { name: "Fire Bolt", spell: "fire_bolt" }],
  } as Character;
  bar(armed, [web]);
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "Cut the web");
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls[0]).toMatchObject({
    intent: { type: "cut", target_id: "c2", item: "i1" }, action_text: "I cut at the web around Bo.",
  });
  await userEvent.selectOptions(screen.getByLabelText("With what"), "Fire Bolt");
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls[1]).toMatchObject({ intent: { type: "cut", target_id: "c2", spell: "fire_bolt" } });
});

test("the page says how a web and a possession end", () => {
  expect(api.wayOut(harm({ escape_dc: 12, clings: true }))).toBe(
    "Break free: DC 12, or somebody cuts it with a blade or fire");
  expect(api.wayOut(harm({ name: "Possession" }))).toMatch(/beaten down .*not dying/);
});

test("nobody breaks free of turning to stone", () => {
  const stiff = { ...mira, conditions: ["restrained"] } as Character;
  const stone = harm({ harm: "stone", conditions: ["restrained"], ability: "con" });
  bar(stiff, [stone]);
  expect(screen.queryByRole("option", { name: "Break free" })).toBeNull();
  cleanup();
  bar(stiff, [stone, harm({ conditions: ["restrained"], escape_dc: 12 })]);
  expect(screen.getByRole("option", { name: "Break free" })).toBeTruthy();
});

test("Lay on Hands heals or cures", async () => {
  const lay = {
    key: "lay_on_hands", name: "Lay on Hands", resource: "lay_on_hands", action: "action",
    description: "Heal.", target: "ally", needs_slot: false, needs_amount: true, fight_only: false,
  } as ClassAbility;
  const onUse = vi.fn();
  const sheet = (character: Character) => (
    <CharacterSheet character={character} rules={rules}
      play={{ characters: [mira, bo], enemies: [], disabled: false, onUse } as never} />);
  const { rerender } = render(sheet({ ...mira, abilities_available: [lay] } as never));
  const use = () => screen.getByRole("button", { name: "Use Lay on Hands", hidden: true });
  await userEvent.selectOptions(screen.getByLabelText("Use of Lay on Hands"), "cure");
  expect(screen.queryByLabelText("Amount for Lay on Hands")).toBeNull();
  await userEvent.click(use());
  expect(onUse).toHaveBeenCalledWith({
    ability: "lay_on_hands", target_id: "c1", slot: 0, amount: 0, cure: true,
  });
  rerender(sheet({
    ...mira, abilities_available: [lay],
    resources: [{ ...mira.resources![0], left: 4 }],
  } as never));
  expect((use() as HTMLButtonElement).disabled).toBe(true);
});
