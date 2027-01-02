import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { ActiveSpell, Character, Rules, Seat, Snapshot } from "../api";
import { ActionBar } from "./Adventure";
import { CharacterSheet } from "./CharacterSheet";
import { CombatStrip } from "./CombatStrip";
import { Party } from "./Party";

const zero = { str: 0, dex: 0, con: 0, int: 0, wis: 0, cha: 0 };
const mira = {
  id: "c1", player_id: "p1", name: "Mira", class_name: "cleric", class_label: "Cleric", level: 1,
  abilities: zero, modifiers: zero, saving_throws: zero, skills: {}, proficient_skills: [],
  proficiency_bonus: 2, hp: 8, max_hp: 13, temp_hp: 0, armor_class: 15, hit_die: 8,
  hit_dice_remaining: 1, spell_slots: { "1": { max: 2, used: 0 } }, conditions: [], status: "ok",
  death_successes: 0, death_failures: 0, items: [], language_labels: [], traits: [],
  masteries: [], gold_cp: 0, caster: "full", feat_spells: [], feat_cast_used: false, xp: 0,
  next_level_xp: 300, level_up: null, effects: { aided: "5" },
  spells: ["bless", "shield_of_faith", "sleep", "light", "blur", "shield", "warding_bond", "beacon_of_hope", "enlarge_reduce"],
} as unknown as Character;
const tor = { ...mira, id: "c2", player_id: "p2", name: "Tor", effects: {} } as Character;
const fallen = { ...mira, id: "c3", player_id: "p3", name: "Una", status: "dead" } as Character;

const spell = (key: string, name: string, kind: string, extra: object = {}) =>
  ({ key, name, kind, level: 1, area: false, classes: ["cleric"], ...extra });
const rules = {
  skills: {}, masteries: {}, spells: {
    bless: spell("bless", "Bless", "boon", { aim: "ally", effect: "+1d4 to attack rolls" }),
    shield_of_faith: spell("shield_of_faith", "Shield of Faith", "boon",
      { aim: "ally", effect: "+2 to armor class", bonus_action: true }),
    sleep: spell("sleep", "Sleep", "hinder", { aim: "enemy", area: true, effect: "sleep until harmed" }),
    blur: spell("blur", "Blur", "boon", { aim: "self", effect: "hard to hit" }),
    shield: spell("shield", "Shield", "boon", { aim: "self", effect: "+5", reaction: true }),
    warding_bond: spell("warding_bond", "Warding Bond", "boon", { aim: "other", effect: "half" }),
    beacon_of_hope: spell("beacon_of_hope", "Beacon of Hope", "boon", { aim: "ally", area: true, effect: "hope" }),
    light: spell("light", "Light", "utility", { level: 0 }),
    enlarge_reduce: spell("enlarge_reduce", "Enlarge/Reduce", "boon", { aim: "ally", effect: "grows", choices: [
      { key: "enlarge", label: "Enlarge an ally", aim: "ally", effect: "+1d4 weapon damage" },
      { key: "reduce", label: "Reduce an enemy", aim: "enemy", effect: "1d4 less damage" },
    ] }),
  },
} as unknown as Rules;

const active = (key: string, name: string, tag: string, targets: string[], extra = {}): ActiveSpell =>
  ({ spell: key, name, tag, about: "about it", caster_id: "c1", targets, concentration: true,
    helps: true, ...extra });
const goblin = { id: "g1", monster: "goblin", name: "Goblin", armor_class: 15, hp: 7, max_hp: 7 };
const snapshot = (fight: boolean, spells: ActiveSpell[] = []) => ({
  session: { id: "s1" }, spells, turns: [],
  players: [
    { id: "p1", display_name: "Kim", is_host: true }, { id: "p2", display_name: "Lee", is_host: false },
  ],
  characters: [mira, tor, fallen],
  encounter: fight ? {
    enemies: [goblin], current: 0, round: 1,
    order: [{ id: "c1", side: "party", initiative: 9 }, { id: "g1", side: "enemy", initiative: 5 }],
  } : { enemies: [] },
}) as unknown as Snapshot;
const seat = { token: "t", sessionId: "s1" } as unknown as Seat;

let calls: [string, unknown][];
beforeEach(() => {
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    calls.push([url, JSON.parse(String(init.body))]);
    return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const bar = (fight: boolean, key: string) => render(
  <ActionBar seat={seat} rules={rules} snapshot={snapshot(fight)} character={mira}
    dmBusy={false} offline={false} shortcut={{ n: 1, kind: "cast", choice: { spell: key } }} />);

test("a helping spell offers the living party and says what it does", async () => {
  bar(true, "bless");
  const options = [...(screen.getByLabelText("Target") as HTMLSelectElement).options];
  expect(options.map((o) => o.text)).toEqual(["Mira", "Tor"]);
  expect(screen.getByText("+1d4 to attack rolls")).toBeTruthy();
  await userEvent.selectOptions(screen.getByLabelText("Target"), "Tor");
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls[0][0]).toBe("/api/action/submit_turn");
  expect(calls[0][1]).toMatchObject({ intent: { type: "cast", spell: "bless", target_id: "c2" } });
});

test("a bonus-action spell is cast at once in a fight, and as an action outside one", async () => {
  bar(true, "shield_of_faith");
  await userEvent.click(screen.getByRole("button", { name: "Cast (bonus action)" }));
  expect(calls).toEqual([["/api/character/spells/quick",
    { spell: "shield_of_faith", slot_level: 1, target_id: "c1" }]]);
  cleanup();
  bar(false, "shield_of_faith");
  expect(screen.getByRole("button", { name: "Take action" })).toBeTruthy();
});

test("only what has no effect on the dice is called a story effect", () => {
  bar(true, "sleep");
  expect(screen.getByText("Against all enemies")).toBeTruthy();
  cleanup();
  bar(false, "sleep"); // a guard put to sleep, say
  expect(screen.getByText("Story effect")).toBeTruthy();
  expect((screen.getByRole("button", { name: "Take action" }) as HTMLButtonElement).disabled).toBe(false);
  cleanup();
  bar(true, "blur");
  expect(screen.getByText("On yourself")).toBeTruthy();
  cleanup();
  bar(true, "light");
  expect(screen.getByText("Story effect")).toBeTruthy();
});

test("the sheet shows the spells at work and lets go of the one held", async () => {
  const stop = vi.fn();
  const spells = [
    active("bless", "Bless", "blessed", ["c1", "c2"]),
    active("aid", "Aid", "aided", ["c1"], { caster_id: "c2", concentration: false }),
  ];
  render(<CharacterSheet character={mira} rules={rules} activeSpells={spells} onStopSpell={stop}
    play={{ characters: [mira, tor], enemies: [], disabled: false, onUse: () => undefined }} />);
  const atWork = within(screen.getByRole("group", { name: "Spells at work" }));
  expect(atWork.getByText("Bless")).toBeTruthy();
  expect(screen.getByText("Aid from Tor")).toBeTruthy();
  expect(screen.queryByText("Aided")).toBeNull();
  await userEvent.click(screen.getByLabelText("Stop concentrating on Bless"));
  expect(stop).toHaveBeenCalledOnce();
  cleanup();
  render(<CharacterSheet character={tor} rules={rules} activeSpells={spells} onStopSpell={stop} />);
  expect(screen.queryByText(/Concentrating/)).toBeNull();
});

test("tags show who is under a spell, once per spell", () => {
  const spells = [
    active("bless", "Bless", "blessed", ["c2"]),
    active("bless", "Bless", "blessed", ["c2"], { caster_id: "c2" }),
    active("hold_person", "Hold Person", "held", ["g1"], { helps: false }),
  ];
  render(<Party snapshot={snapshot(true, spells)} online={[]} token="t" isHost={false} disabled={false} />);
  expect(screen.getAllByText("Blessed")).toHaveLength(1);
  render(<CombatStrip snapshot={snapshot(true, spells)} />);
  expect(screen.getByText("Held").className).toBe("chip bad");
});

test("Shield is switched on, not cast", async () => {
  const change = vi.fn();
  const shortcut = vi.fn();
  render(<CharacterSheet character={mira} rules={rules} onAutoShield={change} onShortcut={shortcut} />);
  await userEvent.click(screen.getByRole("tab", { name: "Spells" }));
  const box = screen.getByLabelText(/Cast Shield when/) as HTMLInputElement;
  expect(box.checked).toBe(false);
  await userEvent.click(box);
  expect(change).toHaveBeenCalledWith(true);
  expect(screen.queryByLabelText("Cast Shield")).toBeNull();
  cleanup();
  const without = { ...mira, spells: ["bless"] } as Character;
  render(<CharacterSheet character={without} rules={rules} onAutoShield={change} />);
  expect(screen.queryByLabelText(/Cast Shield when/)).toBeNull();
  cleanup();
  bar(true, "shield");
  expect(screen.getByText(/Shield is a reaction/)).toBeTruthy();
  expect((screen.getByRole("button", { name: "Take action" }) as HTMLButtonElement).disabled).toBe(true);
});

test("a bond needs somebody else, and a beacon reaches everyone", () => {
  bar(true, "warding_bond");
  const options = [...(screen.getByLabelText("Target") as HTMLSelectElement).options];
  expect(options.map((o) => o.text)).toEqual(["Tor"]);
  cleanup();
  bar(false, "beacon_of_hope");
  expect(screen.getByText("On the whole party")).toBeTruthy();
  expect((screen.getByRole("button", { name: "Take action" }) as HTMLButtonElement).disabled).toBe(false);
});

test("the images left are counted", () => {
  const spells = [active("mirror_image", "Mirror Image", "mirrored", ["c2"], { left: 2 })];
  render(<Party snapshot={snapshot(true, spells)} online={[]} token="t" isHost={false} disabled={false} />);
  expect(screen.getByText("Mirrored (2)")).toBeTruthy();
});

const gripped = { ...mira, conditions: ["grappled", "restrained"] } as Character;
const withConditions = (character: Character, fight = true) => render(
  <ActionBar seat={seat} rules={rules} snapshot={snapshot(fight)} character={character}
    dmBusy={false} offline={false} shortcut={null} />);

test("breaking free is offered only while something holds on", async () => {
  withConditions(mira);
  expect(screen.queryByRole("option", { name: "Break free" })).toBeNull();
  cleanup();
  const { rerender } = withConditions(gripped);
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "Break free");
  rerender(<ActionBar seat={seat} rules={rules} snapshot={snapshot(true)} character={mira}
    dmBusy={false} offline={false} shortcut={null} />);
  expect((screen.getByLabelText("Action type") as HTMLSelectElement).value).toBe("free");
  rerender(<ActionBar seat={seat} rules={rules} snapshot={snapshot(true)} character={gripped}
    dmBusy={false} offline={false} shortcut={null} />);
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls[0][1]).toMatchObject({
    intent: { type: "escape" }, action_text: "I struggle to break free.",
  });
});

test("someone paralyzed can only hold back, and only a fight takes the choice away", async () => {
  const still = { ...mira, conditions: ["paralyzed"] } as Character;
  withConditions(still);
  expect(screen.queryByLabelText("Action type")).toBeNull();
  expect(screen.getByText(/You are paralyzed: you can only hold back/)).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls[0][1]).toMatchObject({ intent: { type: "pass" } });
  cleanup();
  withConditions(still, false);
  expect(screen.getByLabelText("Action type")).toBeTruthy();
});

test("the sheet says who holds the character and what ends it", () => {
  const base = { target_id: "c1", source: "Crocodile", ability: "", dc: 0, escape_dc: 0, lasts: "fight" as const };
  render(<CharacterSheet character={gripped} rules={rules} afflictions={[
    { ...base, conditions: ["grappled", "restrained"], escape_dc: 12 },
    { ...base, source: "Ghoul", conditions: ["paralyzed"], ability: "con", dc: 10 },
    { ...base, source: "Couatl", conditions: ["poisoned"], lasts: "day" },
    { ...base, target_id: "c2", source: "Wolf", conditions: ["poisoned"] },
  ]} />);
  expect(screen.getByText("Grappled, Restrained from Crocodile. Break free: DC 12.")).toBeTruthy();
  expect(screen.getByText("Paralyzed from Ghoul. CON save after each turn.")).toBeTruthy();
  expect(screen.getByText("Poisoned from Couatl. Until a long rest.")).toBeTruthy();
  expect(screen.queryByText(/Wolf/)).toBeNull();
});

test("the sheet names the spell and the creature behind a condition", () => {
  const known = { ...rules, spells: { ...rules.spells, hold_person: spell("hold_person", "Hold Person", "hinder") } } as unknown as Rules;
  const base = { target_id: "c1", source: "Cult Fanatic 1", dc: 11, escape_dc: 0, lasts: "fight" as const };
  render(<CharacterSheet character={mira} rules={known}
    activeSpells={[active("bless", "Bless", "blessed", ["c1"],
      { caster_id: "cult-fanatic-1", caster: "Cult Fanatic 1", helps: false })]}
    afflictions={[
      { ...base, conditions: ["paralyzed"], ability: "wis", spell: "hold_person" },
      { ...base, conditions: ["unconscious"], ability: "", spell: "sleep" },
      { ...base, conditions: [], ability: "con", spell: "hold_person" },
    ]} />);
  expect(screen.getByText("Paralyzed by Hold Person from Cult Fanatic 1. WIS save after each turn.")).toBeTruthy();
  expect(screen.getByText(/Until harmed or shaken awake/)).toBeTruthy();
  expect(screen.getByText("Hold Person from Cult Fanatic 1. CON save after each turn.")).toBeTruthy();
  expect(screen.getByText(/Bless from Cult Fanatic 1/)).toBeTruthy();
  expect(screen.queryByText(/Concentrating on/)).toBeNull();
});

test("Counterspell has a switch for those who know it", async () => {
  const onAutoCounterspell = vi.fn();
  const { rerender } = render(<CharacterSheet character={mira} rules={rules}
    onAutoCounterspell={onAutoCounterspell} />);
  await userEvent.click(screen.getByRole("tab", { name: "Spells" }));
  expect(screen.queryByLabelText(/Cast Counterspell/)).toBeNull();
  rerender(<CharacterSheet character={{ ...mira, spells: [...mira.spells, "counterspell"] }} rules={rules}
    onAutoCounterspell={onAutoCounterspell} />);
  await userEvent.click(screen.getByLabelText(/Cast Counterspell/));
  expect(onAutoCounterspell).toHaveBeenCalledWith(true);
});

test("the charmed cannot pick their charmer, and an ally can shake them", async () => {
  const bo = { ...mira, id: "c2", name: "Bo", conditions: ["charmed"] } as Character;
  const base = snapshot(true);
  const charm = {
    target_id: "c1", source_id: "d1", source: "Dryad 1", name: "Fey Charm", conditions: ["charmed"],
    ability: "wis", dc: 14, escape_dc: 0, lasts: "fight" as const, rouses: "any" as const,
  };
  const dryad = { ...base.encounter.enemies[0], id: "d1", monster: "dryad", name: "Dryad 1" };
  const spelled = {
    ...base, characters: [mira, bo],
    encounter: {
      ...base.encounter, enemies: [dryad, ...base.encounter.enemies],
      afflictions: [charm, { ...charm, target_id: "c2" }],
    },
  };
  const props = { seat, rules, character: mira, dmBusy: false, offline: false, shortcut: null };
  const { rerender } = render(<ActionBar {...props} snapshot={spelled} />);
  expect(screen.getByText(/Charmed by Dryad 1: you will not harm it/)).toBeTruthy();
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "Attack");
  const targets = screen.getByLabelText("Target") as HTMLSelectElement;
  expect([...targets.options].map((o) => o.text)).toEqual(["Goblin"]);
  rerender(<ActionBar {...props} snapshot={{
    ...spelled, encounter: { ...spelled.encounter, enemies: [dryad] },
  }} />);
  expect((screen.getByRole("button", { name: "Take action" }) as HTMLButtonElement).disabled).toBe(true);
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "Shake an ally");
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls[0][1]).toMatchObject({ intent: { type: "wake", target_id: "c2" } });
});

test("the sheet says who has charmed someone and what ends it", () => {
  const charm = {
    target_id: "c1", source: "Harpy 1", name: "Luring Song", conditions: ["charmed", "incapacitated"],
    ability: "wis", dc: 11, escape_dc: 0, lasts: "fight" as const,
  };
  const { rerender } = render(<CharacterSheet character={mira} rules={rules}
    afflictions={[{ ...charm, rouses: "others" }]} />);
  expect(screen.getByText(/^Charmed by Harpy 1 \(Luring Song\)\..*when somebody else harms you/)).toBeTruthy();
  rerender(<CharacterSheet character={mira} rules={rules} afflictions={[{ ...charm, rouses: "any" }]} />);
  expect(screen.getByText(/whenever you are harmed/)).toBeTruthy();
});

test("a sleeping ally can be shaken awake", async () => {
  const sleeper = { ...mira, id: "c2", name: "Bo", conditions: ["unconscious"] } as Character;
  const base = snapshot(true);
  const asleep = {
    ...base, characters: [mira, sleeper],
    encounter: { ...base.encounter, afflictions: [{
      target_id: "c2", source: "Dust Mephit 1", conditions: ["unconscious"], ability: "", dc: 0,
      escape_dc: 0, lasts: "fight" as const, spell: "sleep",
    }] },
  };
  render(<ActionBar seat={seat} rules={rules} snapshot={asleep} character={mira}
    dmBusy={false} offline={false} shortcut={null} />);
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "Shake an ally");
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls[0][1]).toMatchObject({
    intent: { type: "wake", target_id: "c2" }, action_text: "I shake Bo to bring them to their senses.",
  });
});

test("a spell with several effects asks which, and the effect decides the target", async () => {
  bar(true, "enlarge_reduce");
  const targets = () => [...(screen.getByLabelText("Target") as HTMLSelectElement).options].map((o) => o.text);
  expect(targets()).toEqual(["Mira", "Tor"]);
  expect(screen.getByText("+1d4 weapon damage")).toBeTruthy();
  await userEvent.selectOptions(screen.getByLabelText("Effect"), "Reduce an enemy");
  expect(targets()).toEqual(["Goblin"]);
  expect(screen.getByText("1d4 less damage")).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls[0][1]).toMatchObject({
    intent: { type: "cast", spell: "enlarge_reduce", target_id: "g1", choice: "reduce" },
    action_text: "I cast Enlarge reduce, Reduce an enemy, at Goblin.",
  });
});

test("other spells send no choice", async () => {
  bar(true, "bless");
  expect(screen.queryByLabelText("Effect")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect((calls[0][1] as { intent: object }).intent).not.toHaveProperty("choice");
});

const again = (key: string, name: string, how: "bonus" | "action", extra = {}) =>
  active(key, name, "at work", ["c1"], { again: how, ready: true, bound: false, ...extra });
const withSpells = (spells: ActiveSpell[], encounter = {}) => {
  const shown = snapshot(true, spells);
  return { ...shown, encounter: { ...shown.encounter, ...encounter } } as Snapshot;
};
const barWith = (shown: Snapshot, kind: "again" | "cast", choice = {}) => render(
  <ActionBar seat={seat} rules={rules} snapshot={shown} character={mira}
    dmBusy={false} offline={false} shortcut={{ n: 1, kind, choice }} />);

test("a spell at work strikes again as a bonus action, at once", async () => {
  barWith(withSpells([again("spiritual_weapon", "Spiritual Weapon", "bonus")]), "again");
  await userEvent.click(screen.getByRole("button", { name: "Strike (bonus action)" }));
  expect(calls).toEqual([["/api/character/spells/quick",
    { spell: "spiritual_weapon", again: true, slot_level: 0, target_id: "g1" }]]);
});

test("one that takes the action goes to the Dungeon Master", async () => {
  barWith(withSpells([again("witch_bolt", "Witch Bolt", "action", { bound: true })]), "again");
  expect(screen.queryByLabelText("Target")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls[0][1]).toMatchObject({ intent: { type: "again", spell: "witch_bolt" } });
});

test("striking again is offered only while it is possible", () => {
  const offered = () => screen.queryByRole("option", { name: "Strike again with a spell" });
  const weapon = again("spiritual_weapon", "Spiritual Weapon", "bonus");
  for (const [spells, encounter] of [
    [[], {}], [[{ ...weapon, ready: false }], {}], [[weapon], { bonus_used: true }],
    [[{ ...weapon, caster_id: "c2" }], {}],
  ] as [ActiveSpell[], object][]) {
    barWith(withSpells(spells, encounter), "again");
    expect(offered()).toBeNull();
    cleanup();
  }
  barWith(withSpells([weapon]), "again");
  expect(offered()).not.toBeNull();
});

test("Dispel Magic offers whoever a creature has enchanted, friend or foe", async () => {
  rules.spells.dispel_magic = spell("dispel_magic", "Dispel Magic", "boon",
    { aim: "any", effect: "ends spells" }) as never;
  const caster = { ...mira, spells: ["dispel_magic"] } as Character;
  const shown = withSpells([
    active("blur", "Blur", "blurred", ["g1"], { caster: "Goblin", caster_id: "g1" }),
    active("bless", "Bless", "blessed", ["c1"]),
    active("hold_person", "Hold Person", "held", ["c2"], { caster: "Goblin", caster_id: "g1" }),
  ]);
  render(<ActionBar seat={seat} rules={rules} snapshot={shown} character={caster}
    dmBusy={false} offline={false} shortcut={{ n: 1, kind: "cast", choice: { spell: "dispel_magic" } }} />);
  const options = [...(screen.getByLabelText("Target") as HTMLSelectElement).options];
  expect(options.map((o) => o.text)).toEqual(["Tor", "Goblin"]);
  cleanup();
  render(<ActionBar seat={seat} rules={rules} snapshot={snapshot(true)} character={caster}
    dmBusy={false} offline={false} shortcut={{ n: 1, kind: "cast", choice: { spell: "dispel_magic" } }} />);
  expect(screen.getByText("Story effect")).toBeTruthy();
});

test("an arrow of slaying is chosen next to the bow", async () => {
  const bow = (name: string, weapon: string) =>
    ({ id: name, name, quantity: 1, item_type: "weapon", properties: { weapon, damage: "1d8" } });
  const archer = { ...mira, items: [
    bow("Longbow", "longbow"), bow("Mace", "mace"),
    { id: "a1", name: "Arrow of Slaying (Dragon)", quantity: 1, item_type: "gear", properties: {} },
  ] } as unknown as Character;
  render(<ActionBar seat={seat} rules={rules} snapshot={snapshot(true)} character={archer}
    dmBusy={false} offline={false} shortcut={{ n: 1, kind: "attack", choice: { weapon: "Mace" } }} />);
  expect(screen.queryByLabelText("Arrow")).toBeNull();
  await userEvent.selectOptions(screen.getByLabelText("Weapon"), "Longbow");
  await userEvent.selectOptions(screen.getByLabelText("Arrow"), "Arrow of Slaying (Dragon)");
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls[0][1]).toMatchObject(
    { intent: { type: "attack", item: "Longbow", arrow: "Arrow of Slaying (Dragon)" } });
});

test("the party list shows who is in the air", () => {
  const shown = snapshot(true);
  shown.characters = [{ ...mira, flying: true }, tor];
  render(<Party snapshot={shown} token="t" isHost={false} disabled={false} online={[]} />);
  expect(screen.getAllByText("In the air")).toHaveLength(1);
});

test("a cursed hero may change shape, and then strikes with claws first", async () => {
  const show = (beast: object, fight = true) => render(
    <ActionBar seat={seat} rules={rules} snapshot={snapshot(fight)}
      character={{ ...mira, beast: { kind: "werewolf", changed: false, ready: true, ...beast } } as Character}
      dmBusy={false} offline={false} shortcut={{ n: 1, kind: "change", choice: {} }} />);
  for (const [beast, fight] of [[{ ready: false }, true], [{ changed: true }, true], [{}, false]] as const) {
    show(beast, fight);
    expect(screen.queryByRole("option", { name: "Change shape" })).toBeNull();
    cleanup();
  }
  show({});
  expect(screen.getByText(/the beast takes\s+your next turn/)).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(calls[0][1]).toMatchObject({ intent: { type: "change" } });
  cleanup();
  show({ changed: true });
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "attack");
  expect((screen.getByLabelText("Weapon") as HTMLSelectElement).selectedOptions[0].text)
    .toBe("Shape of the werewolf");
});
