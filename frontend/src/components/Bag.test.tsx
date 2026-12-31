import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import type { Character, Item, Rules, Seat, Snapshot } from "../api";
import { ActionBar } from "./Adventure";
import { Bag, usable } from "./Bag";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const thing = (over: Partial<Item>): Item => ({
  id: over.name!, name: "Thing", quantity: 1, item_type: "gear", properties: {}, place: "",
  worn: false, charges: null, ...over,
});
const mail = thing({ name: "Chain Mail", item_type: "armor", place: "armor", worn: true });
const ring = thing({ name: "Ring of Protection", place: "ring", attunes: true,
  works: "+1 Armor Class; +1 to saving throws." });
const shield = thing({ name: "Shield", item_type: "armor", place: "shield" });
const plate = thing({ name: "Plate Armor", item_type: "armor", place: "armor",
  cannot_wear: "A wizard is not trained to use Plate Armor" });
const wand = thing({ name: "Wand of Fireballs", place: "held", attunes: true, worn: true,
  charges: { max: 7, left: 3, on_hit: 0, casts: [{ spell: "fireball", cost: 1, most: 7 }] } });

const rules = {
  masteries: {}, skills: {},
  spells: {
    shield_of_faith: { key: "shield_of_faith", name: "Shield of Faith", level: 1, kind: "boon",
      aim: "ally", bonus_action: true },
    fireball: { key: "fireball", name: "Fireball", level: 3, kind: "save", area: true } },
} as unknown as Rules;
const hero = (items: Item[]) => ({
  id: "c1", name: "Ada", status: "ok", class_name: "fighter", level: 5, items, gold_cp: 0,
  masteries: [], spells: [], feat_spells: [], spell_slots: {}, conditions: [], attuned: [1, 3],
}) as unknown as Character;

test("worn things stand apart and come off, others go on", async () => {
  const wear = vi.fn();
  render(<Bag character={hero([mail, ring, plate])} rules={rules} onWear={wear} />);
  const worn = within(screen.getByRole("list", { name: "Worn" }));
  expect(worn.getByText(/Armor:/)).toBeTruthy();
  expect(worn.queryByText(/Ring of Protection/)).toBeNull();
  expect(screen.getByText(/Attuned to 1 of 3/)).toBeTruthy();
  expect(screen.getByText("+1 Armor Class; +1 to saving throws.")).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Take off: Chain Mail" }));
  expect(wear).toHaveBeenLastCalledWith("Chain Mail", false);
  await userEvent.click(screen.getByRole("button", { name: "Put on: Ring of Protection" }));
  expect(wear).toHaveBeenLastCalledWith("Ring of Protection", true);
  // What can never be worn says why instead of offering a button.
  expect(screen.queryByRole("button", { name: /Plate Armor/ })).toBeNull();
  expect(screen.getByText(/not trained to use Plate Armor/)).toBeTruthy();
});

test("in a fight only the shield can change", () => {
  render(<Bag character={hero([mail, ring, shield])} rules={rules} fighting
    onWear={vi.fn()} onDrop={vi.fn()} />);
  expect(screen.getAllByRole("button", { name: /Put on|Take off/ }).map((b) => b.ariaLabel))
    .toEqual(["Put on: Shield"]);
  expect(screen.queryByLabelText("Throw away one Chain Mail")).toBeNull();
  expect(screen.getByLabelText("Throw away one Ring of Protection")).toBeTruthy();
});

test("only what can be used now is offered", () => {
  const spent = { ...wand, id: "w2", name: "Wand of Web", charges: { ...wand.charges!, left: 0 } };
  const unworn = { ...wand, id: "w3", name: "Wand of Fear", worn: false };
  const staff = { ...wand, id: "s", name: "Staff of Withering",
    charges: { max: 3, left: 3, on_hit: 1, casts: [] } };
  const potion = thing({ name: "Potion of Healing", item_type: "potion" });
  expect(usable([wand, { ...wand, id: "w4" }, spent, unworn, staff, potion, ring]).map((i) => i.name))
    .toEqual(["Wand of Fireballs", "Potion of Healing"]);
});

test("a scroll the class cannot read says why and is not offered", () => {
  const foreign = thing({ name: "Spell Scroll (Fireball)", scroll: "fireball",
    cannot_read: "Fireball is not on the fighter spell list" });
  const mine = thing({ name: "Spell Scroll (Bless)", scroll: "bless", cannot_read: "" });
  expect(usable([foreign, mine]).map((i) => i.name)).toEqual(["Spell Scroll (Bless)"]);
  render(<Bag character={hero([foreign])} rules={rules} onShortcut={vi.fn()} />);
  expect(screen.getByText(/not on the fighter spell list/)).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^Use/ })).toBeNull();
});

function bar(items: Item[], fighting = false) {
  const sent: unknown[] = [];
  vi.stubGlobal("fetch", async (_url: string, init: RequestInit) => {
    const body = JSON.parse(String(init.body));
    sent.push(body.intent ?? body);
    return new Response("{}", { status: 200, headers: { "content-type": "application/json" } });
  });
  const character = hero(items);
  const snapshot = {
    characters: [character], companions: [],
    encounter: { enemies: [{ id: "ogre-1", name: "Ogre", hp: 9 }], current: 0,
      order: fighting ? [{ side: "party", id: "c1", initiative: 9 }] : [] },
  } as unknown as Snapshot;
  render(<ActionBar seat={{ token: "t", sessionId: "s1" } as Seat} rules={rules}
    snapshot={snapshot} character={character} dmBusy={false} offline={false} />);
  return sent;
}

test("a wand casts its spell with the charges chosen", async () => {
  const sent = bar([wand]);
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "use_item");
  const amount = screen.getByLabelText("Charges") as HTMLSelectElement;
  expect([...amount.options].map((o) => o.value)).toEqual(["1", "2", "3"]);
  await userEvent.selectOptions(amount, "2");
  expect(screen.getByText("Against all enemies")).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(sent).toEqual([
    { type: "use_item", item: "Wand of Fireballs", spell: "fireball", charges: 2 },
  ]);
});

test("a magic weapon can spend charges on its hit", async () => {
  const sent = bar([thing({ name: "Staff of Striking", item_type: "weapon", worn: true,
    place: "held", charges: { max: 10, left: 2, on_hit: 3, casts: [] } })]);
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "attack");
  await userEvent.selectOptions(screen.getByLabelText("Charges"), "2");
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(sent).toEqual([
    { type: "attack", target_id: "ogre-1", item: "Staff of Striking", charges: 2 },
  ]);
});

test("a scroll is read without charges or a slot", async () => {
  const sent = bar([thing({ name: "Spell Scroll (Fireball)", scroll: "fireball" })]);
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "use_item");
  expect(screen.queryByLabelText("Charges")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Take action" }));
  expect(sent).toEqual([{ type: "use_item", item: "Spell Scroll (Fireball)" }]);
});

test("in a fight a bonus-action scroll is read at once", async () => {
  const name = "Spell Scroll (Shield of Faith)";
  const sent = bar([thing({ name, scroll: "shield_of_faith" })], true);
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "use_item");
  await userEvent.click(screen.getByRole("button", { name: "Cast (bonus action)" }));
  expect(sent).toEqual([
    { spell: "shield_of_faith", slot_level: 0, target_id: "c1", item: name },
  ]);
});

test("a potion says what it does", async () => {
  bar([thing({ name: "Potion of Growth", item_type: "potion", works: "+1d4 weapon damage." })]);
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "use_item");
  expect(screen.getByText("+1d4 weapon damage.")).toBeTruthy();
});

test("a scroll that can be copied offers it, but not in a fight", async () => {
  const copy = vi.fn();
  const scroll = thing({ name: "Spell Scroll (Fly)", scroll: "fly", copy: { price_gp: 150, dc: 13 } });
  const other = thing({ name: "Spell Scroll (Bless)", scroll: "bless", copy: null });
  const { rerender } = render(<Bag character={hero([scroll, other])} rules={rules} onCopy={copy} />);
  const buttons = screen.getAllByRole("button", { name: /Copy into spellbook/ });
  expect(buttons).toHaveLength(1);
  await userEvent.click(buttons[0]);
  expect(copy).toHaveBeenCalledWith(scroll);
  rerender(<Bag character={hero([scroll])} rules={rules} onCopy={copy} fighting />);
  expect(screen.queryByRole("button", { name: /Copy into spellbook/ })).toBeNull();
});

test("a curse is shown once it is known", () => {
  const axe = thing({ name: "Berserker Axe (Greataxe)", place: "held", worn: true, curse: "" });
  const { rerender } = render(<Bag character={hero([axe])} rules={rules} />);
  expect(screen.queryByText(/Cursed/)).toBeNull();
  rerender(<Bag character={hero([{ ...axe, curse: "you may go berserk" }])} rules={rules} />);
  expect(screen.getByText("Cursed: you may go berserk.")).toBeTruthy();
});
