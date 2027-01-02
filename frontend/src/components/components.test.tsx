import { act, cleanup, render, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { downloadText, seatStore, type Character, type Rules, type Snapshot } from "../api";
import { ActionBar, NarrativeLog, lineOutcome } from "./Adventure";
import { mergeTurns, useEarlierTurns } from "../useEarlierTurns";
import { EncounterPicker } from "./EncounterPicker";
import { ReplyLengthPicker } from "./ReplyLengthPicker";
import { TokenMeter, compact } from "./TokenMeter";
import { applyReader, readerStore, ReaderSettings } from "../reader";
import { turnJustCame } from "../useTurnAlert";
import { DiceRoller } from "./DiceRoller";
import { gameReducer, initialState } from "../useGameSocket";
import { AccountPanel } from "./Account";
import { CharacterSheet } from "./CharacterSheet";
import { Chat } from "./Chat";
import { Companions } from "./Companions";
import { DmPanel } from "./DmPanel";
import { Whispers } from "./Whispers";
import { MonsterPicker, crLabel } from "./MonsterPicker";
import { LevelUp } from "./LevelUp";
import { Lobby, codeFromAddress } from "./Lobby";
import { LootPanel } from "./LootPanel";
import { Notifications, dmNoticesFor, noticesFor } from "./Notifications";
import { Markdown, Reference } from "./Reference";
import { CombatStrip } from "./CombatStrip";
import { TurnTimerPicker } from "./TurnTimerPicker";
import { Encounter, Party, RestPanel } from "./Sidebar";

const stubCalls = () => {
  const calls: [string, string, unknown][] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    calls.push([url, init.method!, init.body ? JSON.parse(init.body as string) : null]);
    return { ok: true, status: 200, json: async () => ({}) };
  }));
  return calls;
};

test("the start page shows the logo, and its name is read only once", () => {
  const { container } = render(
    <Lobby recent={[]} onResume={vi.fn()} onForget={vi.fn()} onJoined={vi.fn()} />);
  expect(container.querySelector("img")?.getAttribute("src")).toBe("/logo.svg");
  expect(screen.getByRole("heading", { level: 1, name: "Chronoscroll Engine" })).toBeTruthy();
  expect(screen.queryByRole("img")).toBeNull();
});

test("a chat message goes to the party, not to the DM", async () => {
  const calls = stubCalls();
  const snapshot = {
    session: { id: "s1" },
    chat: [{ id: 1, player_id: "p2", name: "Tomas", text: "ready?", created_at: "" }],
  } as unknown as Snapshot;
  render(<Chat snapshot={snapshot} token="t" playerId="p1" disabled={false} />);
  expect(screen.getByText("Tomas:")).toBeTruthy();
  await userEvent.type(screen.getByLabelText("Message to the party"), "yes{Enter}");
  expect(calls).toEqual([["/api/session/s1/chat", "POST", { message: "yes" }]]);
});

test("a companion takes orders from its owner during a fight", async () => {
  const calls = stubCalls();
  const wolf = {
    id: "w1", owner_id: "c1", monster: "wolf", creature: "Wolf", name: "Fang", kind: "ally",
    hp: 11, max_hp: 11, armor_class: 13, can_attack: true, attacks: ["Bite +4"], command: null,
  };
  const snapshot = {
    session: { id: "s1" }, characters: [hero], companions: [wolf],
    encounter: { enemies: [{ id: "ogre-1", name: "Ogre 1", hp: 5 }] },
  } as unknown as Snapshot;
  const rules = { spells: {} } as unknown as Rules;
  render(<Companions snapshot={snapshot} rules={rules} token="t" character={hero}
    isHost={false} disabled={false} />);
  await userEvent.selectOptions(screen.getByLabelText("Order for Fang"), "attack:ogre-1");
  expect(calls).toEqual([[
    "/api/session/s1/companions/w1/command", "PUT", { action: "attack", target_id: "ogre-1" },
  ]]);
});

test("items are thrown away only after confirming", async () => {
  const dropped = vi.fn();
  const carrying = {
    ...hero, items: [{ id: "i1", name: "Torch", quantity: 3, item_type: "gear", properties: {} }],
  };
  const rules = { spells: {}, masteries: {} } as unknown as Rules;
  render(<CharacterSheet character={carrying} rules={rules} onDrop={dropped} />);
  await userEvent.click(screen.getByLabelText("Throw away one Torch"));
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(dropped).not.toHaveBeenCalled();
  await userEvent.click(screen.getByLabelText("Throw away all Torch"));
  await userEvent.click(screen.getByRole("button", { name: "Throw away" }));
  expect(dropped).toHaveBeenCalledWith("i1", 3);
});

test("a chat message survives an older snapshot", () => {
  const message = { id: 2, player_id: "p1", name: "A", text: "hi", created_at: "" };
  const base = { version: 1, chat: [] } as unknown as Snapshot;
  let state = gameReducer(initialState, { type: "snapshot", state: base });
  state = gameReducer(state, { type: "chat", message });
  state = gameReducer(state, { type: "snapshot", state: base });
  expect(state.snapshot!.chat).toEqual([message]);
});

const dmTable = {
  session: { id: "s1", dm_player_id: "p2" },
  characters: [{ id: "c1", name: "Ada", hp: 7, items: [] }],
  encounter: {
    enemies: [{ id: "goblin-1", monster: "goblin", name: "Goblin 1", hp: 7, max_hp: 7, armor_class: 15 }],
    order: [{ id: "goblin-1", side: "enemy", initiative: 12 }], current: 0, manual: true,
    awaiting: null,
  },
  turns: [{ id: "t1", character_id: "c1", action_text: "I look", narrative: "" }],
} as unknown as Snapshot;
const dmRules = { skills: { perception: "wis" }, monsters: {}, conditions: [] } as unknown as Rules;

test("the DM answers a waiting action and plays a monster", async () => {
  const calls = stubCalls();
  render(<DmPanel snapshot={dmTable} rules={dmRules} token="t" />);
  await userEvent.type(screen.getByLabelText("Narration"), "You see tracks.");
  await userEvent.click(screen.getByText("Send to the party"));
  await userEvent.click(screen.getByText("Auto attack"));
  expect(calls).toEqual([
    ["/api/session/s1/dm/narrate", "POST",
      { text: "You see tracks.", turn_id: "t1", end_turn: false }],
    ["/api/session/s1/dm/monster", "POST",
      { enemy_id: "goblin-1", action: "auto", target_id: "" }],
  ]);
});

test("the DM adds monsters from the toolbox", async () => {
  const calls = stubCalls();
  render(<DmPanel snapshot={dmTable} rules={dmRules} token="t" />);
  await userEvent.clear(screen.getByLabelText("How many"));
  await userEvent.type(screen.getByLabelText("How many"), "3");
  await userEvent.click(screen.getByText("Do it"));
  expect(calls).toEqual([["/api/session/s1/dm/act", "POST", {
    tool: "spawn_enemy", args: { monster: "goblin", count: 3, name: "" },
  }]]);
  await userEvent.click(screen.getByLabelText("Lying in wait"));
  await userEvent.click(screen.getByText("Do it"));
  expect(calls[1][2]).toEqual({
    tool: "spawn_enemy", args: { monster: "goblin", count: 3, name: "", ambush: true },
  });
});

test("the DM harms and heals a monster from its row", async () => {
  const calls = stubCalls();
  render(<DmPanel snapshot={dmTable} rules={dmRules} token="t" />);
  const amount = screen.getByLabelText("Hit points to change for Goblin 1");
  await userEvent.clear(amount);
  await userEvent.type(amount, "4");
  await userEvent.click(screen.getByRole("button", { name: "Harm Goblin 1" }));
  await userEvent.click(screen.getByRole("button", { name: "Heal Goblin 1" }));
  expect(calls).toEqual([
    ["/api/session/s1/dm/act", "POST", { tool: "damage_enemy", args: { enemy_id: "goblin-1", dice: "4" } }],
    ["/api/session/s1/dm/act", "POST", { tool: "heal_enemy", args: { enemy_id: "goblin-1", amount: 4 } }],
  ]);
});

test("the monster picker searches by name and shows challenge and hit points", async () => {
  expect([0.125, 0.25, 0.5, 2].map(crLabel)).toEqual(["1/8", "1/4", "1/2", "2"]);
  const picked = vi.fn();
  render(<MonsterPicker
    monsters={{ goblin: "Goblin", ogre: "Ogre", wolf: "Wolf" }}
    stats={{ goblin: { cr: 0.25, hp: 7, ac: 15 }, ogre: { cr: 2, hp: 59, ac: 11 }, wolf: { cr: 0.25, hp: 11, ac: 13 } }}
    value="goblin" onChange={picked} />);
  const list = screen.getByLabelText("Creature") as HTMLSelectElement;
  expect([...list.options].map((o) => o.text)).toEqual([
    "Goblin · CR 1/4 · 7 HP · AC 15", "Wolf · CR 1/4 · 11 HP · AC 13", "Ogre · CR 2 · 59 HP · AC 11",
  ]);
  await userEvent.type(screen.getByLabelText("Find a creature"), "og");
  expect([...list.options].map((o) => o.value)).toEqual(["ogre"]);
  await userEvent.selectOptions(list, "ogre");
  expect(picked).toHaveBeenCalledWith("ogre");
});

test("the DM can read any character's sheet but not change it", async () => {
  const other = { ...hero, id: "c2", name: "Bryn" };
  const table = { ...dmTable, characters: [hero, other], encounter: { ...dmTable.encounter, enemies: [] } } as unknown as Snapshot;
  const rules = { ...dmRules, spells: {}, masteries: {} } as unknown as Rules;
  render(<DmPanel snapshot={table} rules={rules} token="t" />);
  expect(screen.queryByLabelText("Sheet of")).toBeNull(); // nothing drawn while closed
  const summary = screen.getByText("Character sheets");
  (summary.parentElement as HTMLDetailsElement).open = true;
  summary.parentElement!.dispatchEvent(new Event("toggle"));
  await userEvent.selectOptions(await screen.findByLabelText("Sheet of"), "c2");
  expect(screen.getByRole("heading", { name: "Bryn" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: /throw away|drop|^use/i })).toBeNull();
});

const whisper = (id: number, from: string, to: string) => ({
  id, player_id: from, name: from === "p2" ? "Dana" : "Ada", text: `secret ${id}`, created_at: "",
  to_player_id: to, to_name: to === "p2" ? "Dana" : "Ada",
});

test("whispers stay apart from party chat and are merged once each", () => {
  let state = gameReducer(initialState, { type: "snapshot", state: { version: 1, chat: [] } as unknown as Snapshot });
  state = gameReducer(state, { type: "whisper", message: whisper(2, "p2", "p1") });
  state = gameReducer(state, { type: "whispers", list: [whisper(1, "p1", "p2"), whisper(2, "p2", "p1")] });
  expect(state.whispers.map((w) => w.id)).toEqual([1, 2]);
  expect(state.snapshot!.chat).toEqual([]);
});

const whisperTable = {
  session: { id: "s1", dm_player_id: "p2" },
  players: [{ id: "p1", display_name: "Ada" }, { id: "p2", display_name: "Dana" }, { id: "p3", display_name: "Bo" }],
} as unknown as Snapshot;

test("the DM chooses who to whisper; a player always whispers the DM", async () => {
  const calls = stubCalls();
  const { rerender } = render(
    <Whispers snapshot={whisperTable} whispers={[]} token="t" playerId="p2" disabled={false} />,
  );
  await userEvent.selectOptions(screen.getByLabelText("To"), "p3");
  await userEvent.type(screen.getByLabelText("Whisper"), "Bo is cursed");
  await userEvent.click(screen.getByRole("button", { name: "Whisper" }));
  rerender(<Whispers snapshot={whisperTable} whispers={[whisper(5, "p2", "p1")]} token="t" playerId="p1" disabled={false} />);
  expect(screen.queryByLabelText("To")).toBeNull();
  expect(screen.getByText("Dana → you:")).toBeTruthy();
  await userEvent.type(screen.getByLabelText("Whisper"), "ok");
  await userEvent.click(screen.getByRole("button", { name: "Whisper" }));
  expect(calls).toEqual([
    ["/api/session/s1/whispers", "POST", { to_player_id: "p3", message: "Bo is cursed" }],
    ["/api/session/s1/whispers", "POST", { to_player_id: "p2", message: "ok" }],
  ]);
});

test("there are no whispers while the AI is the Dungeon Master", () => {
  const ai = { ...whisperTable, session: { id: "s1", dm_player_id: null } } as unknown as Snapshot;
  const { container } = render(<Whispers snapshot={ai} whispers={[]} token="t" playerId="p1" disabled={false} />);
  expect(container.textContent).toBe("");
});

const atFour = (points: number) => ({
  ...hero,
  abilities: { str: 19, dex: 14, con: 15, int: 10, wis: 12, cha: 8 },
  level_up: { level: points ? 4 : 3, ability_points: points, cantrips: 0, spells: 0, cantrip_options: [], spell_options: [] },
}) as unknown as Character;

test("level four asks for an ability score improvement and never above 20", async () => {
  const calls = stubCalls();
  render(<LevelUp character={atFour(2)} rules={{ spells: {} } as unknown as Rules} token="t" disabled={false} />);
  const button = screen.getByRole("button", { name: "Level up" }) as HTMLButtonElement;
  expect(button.disabled).toBe(true); // nothing chosen yet
  const strength = screen.getByRole("option", { name: "Strength 19 → 20" }) as HTMLOptionElement;
  expect(strength.disabled).toBe(true); // +2 would pass 20
  await userEvent.selectOptions(screen.getByLabelText("Ability"), "dex");
  await userEvent.click(button);
  expect(calls).toEqual([["/api/character/level-up", "POST", { spells: [], abilities: { dex: 2 } }]]);
});

test("the improvement can be split over two abilities", async () => {
  const calls = stubCalls();
  render(<LevelUp character={atFour(2)} rules={{ spells: {} } as unknown as Rules} token="t" disabled={false} />);
  await userEvent.click(screen.getByLabelText("+1 to two abilities"));
  await userEvent.selectOptions(screen.getByLabelText("First ability"), "str");
  await userEvent.selectOptions(screen.getByLabelText("Second ability"), "con");
  await userEvent.click(screen.getByRole("button", { name: "Level up" }));
  expect(calls).toEqual([["/api/character/level-up", "POST", { spells: [], abilities: { str: 1, con: 1 } }]]);
});

test("other levels show no ability score improvement", () => {
  render(<LevelUp character={atFour(0)} rules={{ spells: {} } as unknown as Rules} token="t" disabled={false} />);
  expect(screen.queryByText("Ability Score Improvement")).toBeNull();
});

test("the DM is told what is waiting", () => {
  expect(dmNoticesFor(dmTable).map((n) => n.id)).toEqual(["dm-reply", "dm-monster"]);
});

test("logging in saves this browser's seat and lists games to continue", async () => {
  localStorage.clear();
  const calls: [string, Record<string, string>][] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    calls.push([url, init.headers as Record<string, string>]);
    const body = url.endsWith("/login") ? { account_token: "acct", username: "mira" }
      : url.endsWith("/me") ? { username: "mira", games: [{
          session_id: "s1", title: "The Keep", is_host: true, player_name: "Mira",
          character: null, last_played: "2026-01-01T00:00:00Z",
        }] }
        : { token: "new", player_id: "p1", state: {} };
    return { ok: true, status: 200, json: async () => body };
  }));
  const joined = vi.fn();
  render(<AccountPanel seats={[{ token: "seat", playerId: "p1", sessionId: "s1", title: "x" }]}
    onJoined={joined} onUser={() => {}} />);
  await userEvent.type(screen.getByLabelText("Username"), "mira");
  await userEvent.type(screen.getByLabelText("Password"), "a long password");
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
  await userEvent.click(await screen.findByRole("button", { name: "Continue The Keep" }));
  expect(calls.map(([url]) => url)).toEqual([
    "/api/account/login", "/api/account/claim", "/api/account/me",
    "/api/account/games/s1/resume",
  ]);
  expect(calls[1][1]).toMatchObject({
    Authorization: "Bearer seat", "X-Account-Token": "acct",
  });
  expect(joined).toHaveBeenCalled();
  localStorage.clear();
});

test("the sheet shows what is left and spends it", async () => {
  const used = vi.fn();
  const monk = {
    ...hero, class_name: "monk", class_label: "Monk",
    resources: [{ key: "ki", name: "Ki points", max: 3, left: 2, points: true, recharge: "short" }],
    spell_slots: { "1": { max: 2, used: 1 } },
    abilities_available: [{
      key: "flurry", name: "Flurry of Blows", resource: "ki", action: "bonus",
      description: "Two strikes.", target: "enemy", needs_slot: false, needs_amount: false,
      fight_only: true,
    }],
  };
  const rules = { spells: {}, masteries: {} } as unknown as Rules;
  render(<CharacterSheet character={monk} rules={rules} play={{
    characters: [monk], enemies: [{ id: "ogre-1", name: "Ogre 1" }], disabled: false,
    onUse: used,
  }} />);
  expect(screen.getByText("2/3")).toBeTruthy();
  expect(screen.getByLabelText("Level 1 spell slots: 1 of 2 left")).toBeTruthy();
  await userEvent.click(screen.getByRole("tab", { name: "Combat" }));
  await userEvent.click(screen.getByRole("button", { name: "Use Flurry of Blows" }));
  expect(used).toHaveBeenCalledWith(
    { ability: "flurry", target_id: "ogre-1", slot: 0, amount: 0 },
  );
});

test("a check can be made by the whole party", async () => {
  const sent: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init: RequestInit) => {
    sent.push(JSON.parse(init.body as string));
    return { ok: true, status: 200, json: async () => ({}) };
  }));
  const rules = { skills: { survival: "wis" }, spells: {} } as unknown as Rules;
  const snapshot = {
    session: { id: "s1" }, characters: [hero, { ...hero, id: "c2" }],
    encounter: { enemies: [] },
  } as unknown as Snapshot;
  const seat = { token: "t", sessionId: "s1", playerId: "p1", title: "x" };
  render(<ActionBar seat={seat} rules={rules} snapshot={snapshot} character={hero}
    dmBusy={false} offline={false} />);
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "check");
  await userEvent.selectOptions(screen.getByLabelText("Who rolls"), "yes");
  await userEvent.click(screen.getByText("Take action"));
  expect(sent).toMatchObject([{
    action_text: "We attempt a Survival check.",
    intent: { type: "check", skill: "survival", group: true },
  }]);
});

test("rulebook text is drawn as headings and tables, never as HTML", () => {
  const text = "## Cover\n**Half** cover\n| A | B |\n|---|---|\n| 1 | 2 |\n<img src=x>";
  const { container } = render(<Markdown text={text} />);
  expect(screen.getByRole("heading", { name: "Cover" })).toBeTruthy();
  expect(container.querySelector("strong")!.textContent).toBe("Half");
  expect(container.querySelectorAll("tr")).toHaveLength(2);
  expect(container.querySelector("img")).toBeNull();
  expect(screen.getByText("<img src=x>")).toBeTruthy();
});

test("the rulebook lists a section, searches it and opens an entry", async () => {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => ({
    ok: true,
    status: 200,
    json: async () => url.endsWith("/reference")
      ? [{
          key: "monsters", label: "Monsters", entries: [
            { key: "ogre", name: "Ogre", summary: "CR 2 giant" },
            { key: "wolf", name: "Wolf", summary: "CR 1/4 beast" },
          ],
        }]
      : { name: "Ogre", text: "A large giant." },
  })));
  render(<Reference start={{ section: "monsters" }} onClose={() => {}} />);
  await userEvent.type(screen.getByLabelText("Search the rulebook"), "giant");
  expect(screen.queryByText("Wolf")).toBeNull();
  await userEvent.click(await screen.findByRole("button", { name: /Ogre/ }));
  expect(await screen.findByText("A large giant.")).toBeTruthy();
});

const scores = { str: 16, dex: 14, con: 14, int: 10, wis: 12, cha: 8 };
const mods = { str: 3, dex: 2, con: 2, int: 0, wis: 1, cha: -1 };
const hero: Character = {
  id: "c1", player_id: "p1", name: "Ada", class_name: "fighter", class_label: "Fighter",
  level: 1, abilities: scores, modifiers: mods, saving_throws: mods, skills: { athletics: 5 },
  proficient_skills: ["athletics"], proficiency_bonus: 2, hp: 7, max_hp: 12, temp_hp: 0,
  armor_class: 18, hit_die: 10, hit_dice_remaining: 1, spell_slots: {}, spells: [],
  conditions: [], status: "ok", death_successes: 0, death_failures: 0, items: [],
  race: "orc", race_label: "Orc", subrace_label: "Mountain Orc", subclass_label: "Champion",
  background_label: "Soldier", alignment_label: "Neutral", language_labels: ["Common", "Orcish"],
  traits: [], masteries: [], gold_cp: 1234, caster: "",
  feat: "savage_attacker", feat_label: "Savage Attacker", feat_description: "Roll twice.",
  feat_spells: [], feat_cast_used: false, xp: 120, next_level_xp: 300, level_up: null,
};
const rules = {
  skills: {}, classes: {}, spells: {}, masteries: {},
} as unknown as Rules;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("shows the sheet from the server with nothing to edit", () => {
  const { container } = render(<CharacterSheet character={hero} rules={rules} />);
  expect(screen.getByTestId("hp").textContent).toContain("7 / 12 HP");
  expect(screen.getByTestId("mod-str").textContent).toBe("+3");
  expect(screen.getByTestId("score-str").textContent).toBe("16");
  expect(screen.getByText("Money: 12 gp 3 sp 4 cp")).toBeTruthy();
  expect(screen.getByText("Languages: Common, Orcish")).toBeTruthy();
  expect(screen.getByText("Feat: Savage Attacker")).toBeTruthy();
  // The only buttons without a way to act are the tabs.
  expect(container.querySelectorAll("input, select, textarea, button:not([role=tab])")).toHaveLength(0);
});

test("a retried action reuses its id; the next action gets a new one", async () => {
  const ids: string[] = [];
  let fail = true;
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init: RequestInit) => {
    ids.push(JSON.parse(init.body as string).client_action_id);
    const ok = !fail;
    fail = false;
    return { ok, status: ok ? 200 : 502, json: async () => (ok ? {} : { detail: "model offline" }) };
  }));
  const snapshot = { characters: [hero], encounter: { enemies: [] } } as unknown as Snapshot;
  render(
    <ActionBar
      seat={{ token: "t", playerId: "p1", sessionId: "s1", title: "x" }}
      rules={rules}
      snapshot={snapshot} character={hero} dmBusy={false} offline={false}
    />,
  );
  const box = screen.getByLabelText("Action description") as HTMLTextAreaElement;
  const button = screen.getByText("Take action");
  await userEvent.type(box, "I listen");
  await userEvent.click(button);
  expect((await screen.findByRole("alert")).textContent).toBe("model offline");
  expect(box.value).toBe("I listen");
  await userEvent.click(button);
  await waitFor(() => expect(box.value).toBe(""));
  await userEvent.type(box, "I listen");
  await userEvent.click(button);
  await waitFor(() => expect(ids).toHaveLength(3));
  expect(ids[0]).toBe(ids[1]);
  expect(ids[2]).not.toBe(ids[1]);
});

test("leaving a fight is proposed with an approach, with no way to just end it", async () => {
  const bodies: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init: RequestInit) => {
    bodies.push(JSON.parse(init.body as string));
    return { ok: true, status: 201, json: async () => ({}) };
  }));
  const snapshot = {
    session: { id: "s1" }, characters: [hero], rest: null,
    encounter: { enemies: [{ id: "g", name: "Goblin", armor_class: 15, hp: 7, max_hp: 7 }] },
  } as unknown as Snapshot;
  render(<Encounter snapshot={snapshot} token="t" character={hero} isHost disabled={false} />);
  expect(screen.queryByText("End encounter")).toBeNull();
  await userEvent.selectOptions(screen.getByLabelText("Negotiation approach"), "intimidation");
  await userEvent.click(screen.getByText("Negotiate"));
  expect(bodies).toEqual([{ type: "negotiate", approach: "intimidation" }]);
});

test("only the host sees Remove, and it asks before removing", async () => {
  const calls: [string, string][] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    calls.push([url, init.method!]);
    return { ok: true, status: 200, json: async () => ({}) };
  }));
  const snapshot = {
    session: { id: "s1" }, characters: [], encounter: { enemies: [] },
    players: [
      { id: "h", display_name: "Mira", is_host: true },
      { id: "g", display_name: "Tomas", is_host: false },
    ],
  } as unknown as Snapshot;
  const party = (isHost: boolean) => (
    <Party snapshot={snapshot} online={[]} token="t" isHost={isHost} disabled={false} />
  );
  const view = render(party(false));
  expect(screen.queryByRole("button")).toBeNull();
  view.rerender(party(true));
  expect(screen.getAllByRole("button")).toHaveLength(1);
  await userEvent.click(screen.getByLabelText("Remove Tomas"));
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(calls).toEqual([]);
  await userEvent.click(screen.getByLabelText("Remove Tomas"));
  await userEvent.click(screen.getByRole("button", { name: "Remove" }));
  await waitFor(() => expect(calls).toEqual([["/api/session/s1/players/g", "DELETE"]]));
});

const friend = { ...hero, id: "c2", name: "Bo", player_id: "p2" };

function fighting(current: number, rest: Snapshot["rest"] = null) {
  return {
    session: { id: "s1" }, characters: [hero, friend], rest,
    encounter: {
      enemies: [{ id: "g", name: "Goblin", armor_class: 15, hp: 7, max_hp: 7 }],
      order: [
        { id: "c1", side: "party", initiative: 15 },
        { id: "c2", side: "party", initiative: 12 },
        { id: "g", side: "enemy", initiative: 3 },
      ],
      current, round: 2,
    },
  } as unknown as Snapshot;
}

test("tells a player about a suggestion until they answer it", () => {
  const rest = { kind: "long", approach: "", proposed_by: "c2", plans: {} } as Snapshot["rest"];
  const waiting = { ...fighting(1, rest), encounter: { enemies: [] } } as Snapshot;
  expect(noticesFor(waiting, "c1")[0].text).toContain("Bo suggests a long rest");
  const answered = {
    ...waiting,
    rest: { ...rest!, plans: { c1: { activity: "sleep", hit_dice: 0, ready: true } } },
  };
  expect(noticesFor(answered, "c1")).toEqual([]);
  render(<Notifications notices={noticesFor(waiting, "c1")} />);
  expect(screen.getByRole("status").textContent).toContain("Your answer is needed");
  expect(document.title).toContain("Your move");
});

test("marks the creatures that shoot from afar", () => {
  const fight = fighting(0);
  fight.encounter.enemies = [
    { ...fight.encounter.enemies[0], shoots: true },
    { ...fight.encounter.enemies[0], id: "o", name: "Orc", shoots: false },
  ];
  render(<Encounter snapshot={fight} token="t" character={hero} isHost={false} disabled={false} />);
  const [goblin, orc] = screen.getAllByRole("listitem");
  expect(goblin.textContent).toContain("shoots from afar");
  expect(orc.textContent).not.toContain("shoots");
});

test("announces your turn and blocks acting before it", () => {
  expect(noticesFor(fighting(0), "c1").map((n) => n.text)).toEqual(["It is your turn."]);
  expect(noticesFor(fighting(1), "c1")).toEqual([]);
  render(
    <ActionBar
      seat={{ token: "t", playerId: "p1", sessionId: "s1", title: "x" }}
      rules={rules} snapshot={fighting(1)} character={hero} dmBusy={false} offline={false}
    />,
  );
  expect(screen.getByText(/Waiting for Bo/)).toBeTruthy();
  expect((screen.getByText("Take action") as HTMLButtonElement).disabled).toBe(true);
});

test("shows the initiative order and limits way-out buttons to your turn", () => {
  render(
    <Encounter snapshot={fighting(1)} token="t" character={hero} isHost disabled={false} />,
  );
  expect(screen.getByLabelText("Initiative order").querySelectorAll("li")).toHaveLength(3);
  expect((screen.getByText("Flee") as HTMLButtonElement).disabled).toBe(true);
  expect(screen.getByText(/Skip Bo/)).toBeTruthy();
});

test("a hurt character spends hit dice on a rest unless they say otherwise", async () => {
  const bodies: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init: RequestInit) => {
    bodies.push(JSON.parse(init.body as string));
    return { ok: true, status: 200, json: async () => ({}) };
  }));
  const snapshot = {
    session: { id: "s1" }, characters: [hero], encounter: { enemies: [] },
    rest: { kind: "short", proposed_by: "c1", plans: {} },
  } as unknown as Snapshot;
  render(<RestPanel snapshot={snapshot} token="t" character={hero} isHost={false} disabled={false} />);
  await userEvent.click(screen.getByText("I’m ready"));
  expect(bodies).toEqual([{ activity: "sleep", hit_dice: 1 }]);
});

test("levelling up asks for the new spells first", async () => {
  const bodies: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init: RequestInit) => {
    bodies.push(JSON.parse(init.body as string));
    return { ok: true, status: 200, json: async () => ({}) };
  }));
  const ready = {
    ...hero, level_up: {
      level: 2, cantrips: 0, spells: 1, cantrip_options: [], spell_options: ["sleep", "shield"],
    },
  };
  render(<LevelUp character={ready} rules={rules} token="t" disabled={false} />);
  const button = screen.getByRole("button", { name: "Level up" }) as HTMLButtonElement;
  expect(button.disabled).toBe(true);
  await userEvent.click(screen.getByLabelText("shield"));
  await userEvent.click(button);
  expect(bodies).toEqual([{ spells: ["shield"] }]);
});

test("loot can be searched for and taken", async () => {
  const calls: [string, unknown][] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    calls.push([url, init.body ? JSON.parse(init.body as string) : null]);
    return { ok: true, status: 200, json: async () => ({}) };
  }));
  const snapshot = {
    session: { id: "s1" }, characters: [hero], encounter: { enemies: [] },
    loot: {
      items: [{ id: "i1", name: "Torch", quantity: 2 }], gold_cp: 700,
      bodies: ["Goblin 1"], search_blocked: null,
    },
  } as unknown as Snapshot;
  render(<LootPanel snapshot={snapshot} token="t" character={hero} disabled={false} />);
  expect(screen.getByText("Unsearched: Goblin 1.")).toBeTruthy();
  expect(screen.queryByText("Split coins")).toBeNull();
  await userEvent.click(screen.getByText("Search for loot"));
  await userEvent.click(screen.getByLabelText("Take Torch"));
  await userEvent.click(screen.getByText("Take coins"));
  expect(calls).toEqual([
    ["/api/session/s1/loot/search", null],
    ["/api/session/s1/loot/take", { what: "i1" }],
    ["/api/session/s1/loot/take", { what: "gold" }],
  ]);
});

test("a planned rest sends the chosen watch and lets elves meditate", async () => {
  const calls: [string, string, unknown][] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    calls.push([url, init.method!, JSON.parse(init.body as string)]);
    return { ok: true, status: 200, json: async () => ({}) };
  }));
  const elf = { ...hero, race: "elf" };
  const snapshot = {
    session: { id: "s1" }, characters: [elf], encounter: { enemies: [] },
    rest: { kind: "long", proposed_by: "c1", plans: {} },
  } as unknown as Snapshot;
  render(<RestPanel snapshot={snapshot} token="t" character={elf} isHost={false} disabled={false} />);
  expect(screen.getByRole("option", { name: "Meditate" })).toBeTruthy();
  expect(screen.queryByText("Start now")).toBeNull();
  await userEvent.selectOptions(screen.getByLabelText("Your night"), "watch_2");
  await userEvent.click(screen.getByText("I\u2019m ready"));
  expect(calls).toEqual([
    ["/api/session/s1/rest/plan", "PUT", { activity: "watch_2", hit_dice: 1 }],
  ]);
});

const seatOf = { token: "t", playerId: "p1", sessionId: "s1", title: "x" };
const calm = { session: { id: "s1" }, characters: [hero], encounter: { enemies: [] } } as unknown as Snapshot;

test("the action bar says why it cannot be used", async () => {
  render(<ActionBar seat={seatOf} rules={rules} snapshot={calm} character={hero}
    dmBusy={false} offline={false} />);
  await userEvent.selectOptions(screen.getByLabelText("Action type"), "use_item");
  expect(screen.getByText(/You have nothing to use/)).toBeTruthy();
  expect((screen.getByText("Take action") as HTMLButtonElement).disabled).toBe(true);
});

test("a sheet shortcut fills in the action bar without sending anything", () => {
  const calls = stubCalls();
  const potion = { id: "i1", name: "Potion of Healing", quantity: 1, item_type: "potion", properties: {} };
  const carrying = { ...hero, items: [potion] };
  const { rerender } = render(<ActionBar seat={seatOf} rules={rules} snapshot={calm}
    character={carrying} dmBusy={false} offline={false} shortcut={null} />);
  rerender(<ActionBar seat={seatOf} rules={rules} snapshot={calm} character={carrying}
    dmBusy={false} offline={false}
    shortcut={{ n: 1, kind: "use_item", choice: { potion: "Potion of Healing" } }} />);
  expect((screen.getByLabelText("Action type") as HTMLSelectElement).value).toBe("use_item");
  expect((screen.getByLabelText("Item") as HTMLSelectElement).value).toBe("Potion of Healing");
  expect(calls).toEqual([]);
});

test("the sheet offers Use, Cast and Attack as shortcuts", async () => {
  const onShortcut = vi.fn();
  const character = {
    ...hero, spells: ["fire_bolt"],
    attacks: [{ name: "Longsword", to_hit: 5, damage: "1d8+3", mastery: "" }],
    items: [
      { id: "i1", name: "Potion of Healing", quantity: 1, item_type: "potion", properties: {} },
      { id: "i2", name: "Torch", quantity: 1, item_type: "gear", properties: {} },
      { id: "i3", name: "Longsword", quantity: 1, item_type: "weapon", properties: {} },
    ],
  };
  const withSpells = { ...rules, spells: { fire_bolt: { key: "fire_bolt", name: "Fire Bolt", level: 0 } } } as unknown as Rules;
  render(<CharacterSheet character={character} rules={withSpells} onShortcut={onShortcut} />);
  await userEvent.click(screen.getByLabelText("Use Potion of Healing"));
  expect(onShortcut).toHaveBeenLastCalledWith({ kind: "use_item", choice: { potion: "Potion of Healing" } });
  await userEvent.click(screen.getByLabelText("Use Torch"));
  expect(onShortcut).toHaveBeenLastCalledWith({ kind: "free", text: "I use my Torch." });
  expect(screen.queryByLabelText("Use Longsword")).toBeNull(); // weapons are for attacking
  await userEvent.click(screen.getByLabelText("Cast Fire Bolt"));
  expect(onShortcut).toHaveBeenLastCalledWith({ kind: "cast", choice: { spell: "fire_bolt" } });
  await userEvent.click(screen.getByLabelText("Attack with Longsword"));
  expect(onShortcut).toHaveBeenLastCalledWith({ kind: "attack", choice: { weapon: "Longsword" } });
});

test("arrow keys move between the sheet tabs", async () => {
  render(<CharacterSheet character={hero} rules={rules} />);
  const stats = screen.getByRole("tab", { name: "Stats" });
  stats.focus();
  await userEvent.keyboard("{ArrowRight}");
  const combat = screen.getByRole("tab", { name: "Combat" });
  expect(combat.getAttribute("aria-selected")).toBe("true");
  expect(document.activeElement).toBe(combat);
  expect(combat.getAttribute("aria-controls")).toBe("sheet-panel-Combat");
  await userEvent.keyboard("{ArrowLeft}{ArrowLeft}");
  expect(screen.getByRole("tab", { name: "Bag" }).getAttribute("aria-selected")).toBe("true");
});

test("the confirm dialog defaults to the safe answer, and Escape means no", async () => {
  const dropped = vi.fn();
  const carrying = {
    ...hero, items: [{ id: "i1", name: "Torch", quantity: 1, item_type: "gear", properties: {} }],
  };
  render(<CharacterSheet character={carrying} rules={rules} onDrop={dropped} />);
  const opener = screen.getByLabelText("Throw away one Torch");
  await userEvent.click(opener);
  expect(screen.getByRole("alertdialog")).toBeTruthy();
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Cancel" }));
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(dropped).not.toHaveBeenCalled();
  expect(document.activeElement).toBe(opener); // focus returns to where the player was
});

test("Tab stays inside the confirm dialog", async () => {
  const carrying = {
    ...hero, items: [{ id: "i1", name: "Torch", quantity: 1, item_type: "gear", properties: {} }],
  };
  render(<CharacterSheet character={carrying} rules={rules} onDrop={vi.fn()} />);
  await userEvent.click(screen.getByLabelText("Throw away one Torch"));
  await userEvent.tab(); // Cancel -> Throw away
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Throw away" }));
  await userEvent.tab(); // wraps round to Cancel
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Cancel" }));
});

const goblin = { id: "g1", monster: "goblin", name: "Goblin 1", armor_class: 15, hp: 4, max_hp: 7 };
const fightOn = {
  session: { id: "s1" }, characters: [hero, friend],
  encounter: {
    enemies: [goblin, { ...goblin, id: "g2", name: "Goblin 2", hp: 0 }],
    order: [
      { id: "c1", side: "party", initiative: 15 }, { id: "g1", side: "enemy", initiative: 12 },
      { id: "g2", side: "enemy", initiative: 9 }, { id: "c2", side: "party", initiative: 8 },
    ],
    current: 1, round: 2,
  },
} as unknown as Snapshot;

test("the combat strip shows the round, whose turn it is and the enemies still standing", () => {
  render(<CombatStrip snapshot={fightOn} />);
  expect(screen.getByText("Round 2")).toBeTruthy();
  expect(screen.getByText(/Goblin 1.s turn/)).toBeTruthy();
  const chips = screen.getByRole("list", { name: "Turn order" });
  expect(chips.textContent).toBe("AdaGoblin 1Bo"); // the fallen goblin is not in the order
  expect(chips.querySelector("[aria-current=step]")!.textContent).toBe("Goblin 1");
  expect(screen.getByLabelText("Goblin 1 hit points")).toBeTruthy();
  expect(screen.queryByLabelText("Goblin 2 hit points")).toBeNull();
});

test("the combat strip is absent outside a fight", () => {
  const calm = { ...fightOn, encounter: { enemies: [] } } as unknown as Snapshot;
  const { container } = render(<CombatStrip snapshot={calm} />);
  expect(container.firstChild).toBeNull();
});

test("another player's turn can be nudged from the combat strip", async () => {
  const boTurn = { ...fightOn, encounter: { ...fightOn.encounter, current: 3 } } as unknown as Snapshot;
  const nudge = vi.fn();
  const { rerender } = render(<CombatStrip snapshot={boTurn} />);
  expect(screen.queryByRole("button", { name: /Nudge/ })).toBeNull();
  rerender(<CombatStrip snapshot={boTurn} onNudge={nudge} />);
  await userEvent.click(screen.getByRole("button", { name: "Nudge Bo" }));
  expect(nudge).toHaveBeenCalledOnce();
});

test("a nudge is kept until the turn moves on", () => {
  const turn = (current: number) =>
    ({ ...fightOn, version: current, encounter: { ...fightOn.encounter, current } }) as unknown as Snapshot;
  let state = gameReducer(initialState, { type: "snapshot", state: turn(0) });
  state = gameReducer(state, { type: "nudge", from: "Bo", character: "Ada" });
  state = gameReducer(state, { type: "nudge", from: "Bo", character: "Ada" });
  expect(state.nudge).toEqual({ from: "Bo", count: 2 });
  state = gameReducer(state, { type: "snapshot", state: { ...turn(0), version: 5 } as Snapshot });
  expect(state.nudge).not.toBeNull(); // same turn: still waiting
  state = gameReducer(state, { type: "snapshot", state: { ...turn(1), version: 6 } as Snapshot });
  expect(state.nudge).toBeNull();
});

test("the party list shows health, conditions and whose turn it is", () => {
  const hurt = { ...friend, hp: 3, conditions: ["poisoned"], status: "dying" as const };
  const snapshot = {
    ...fightOn, characters: [hero, hurt],
    encounter: { ...fightOn.encounter, current: 3 }, // Bo's turn
    players: [
      { id: "p1", display_name: "Mira", is_host: true },
      { id: "p2", display_name: "Tomas", is_host: false },
    ],
  } as unknown as Snapshot;
  render(<Party snapshot={snapshot} online={[]} token="t" isHost={false} disabled={false} />);
  expect(screen.getByLabelText("Ada hit points")).toBeTruthy();
  expect(screen.getByText("Poisoned")).toBeTruthy();
  expect(screen.getByText("Dying")).toBeTruthy();
  expect(screen.getAllByText("turn")).toHaveLength(1); // only Bo
});

test("the story names the DM model once, and again only when it changes", () => {
  const turn = (id: string, model: string) => ({
    id, sequence: 1, client_action_id: id, character_id: "c1", action_text: "x", intent: { type: "free" },
    log: [], narrative: "n", notices: [], provider_id: "p", model_id: model, created_at: "",
  });
  const snapshot = {
    characters: [hero], former_characters: [],
    turns: [turn("1", "model-a"), turn("2", "model-a"), turn("3", "model-b")],
  } as unknown as Snapshot;
  render(<NarrativeLog snapshot={snapshot} activeTurn={null} />);
  expect(screen.getAllByText("DM: model-a")).toHaveLength(1);
  expect(screen.getAllByText("DM: model-b")).toHaveLength(1);
});

test("only the host is offered a way to stop a slow DM answer", async () => {
  const snapshot = { characters: [hero], former_characters: [], turns: [] } as unknown as Snapshot;
  const active = { client_action_id: "a", character_id: hero.id, action_text: "I search" };
  const stop = vi.fn();
  const { rerender } = render(<NarrativeLog snapshot={snapshot} activeTurn={active} />);
  expect(screen.queryByRole("button", { name: "Stop this answer" })).toBeNull();
  rerender(<NarrativeLog snapshot={snapshot} activeTurn={active} onStop={stop} />);
  await userEvent.click(screen.getByRole("button", { name: "Stop this answer" }));
  expect(stop).toHaveBeenCalledOnce();
});

test("a free dice roll can be shared to the party chat", async () => {
  const calls: { url: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    calls.push({ url, body: init.body ? JSON.parse(String(init.body)) : null });
    const reply = url.endsWith("/dice/roll") ? { breakdown: "1d20 [14] = 14" } : {};
    return new Response(JSON.stringify(reply), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
  render(<DiceRoller token="t" sessionId="s1" />);
  await userEvent.click(screen.getByRole("button", { name: "Roll" }));
  await userEvent.click(await screen.findByRole("button", { name: /Share 1d20/ }));
  await waitFor(() => expect(screen.getByRole("button", { name: /Share 1d20/ }).textContent).toBe("Shared"));
  expect(calls.at(-1)).toEqual({ url: "/api/session/s1/chat", body: { message: "Rolled 1d20 [14] = 14" } });
  vi.unstubAllGlobals();
});

test("a turn alert fires only when the turn passes to you", () => {
  expect(turnJustCame("a", "me", "me")).toBe(true);
  expect(turnJustCame(null, "me", "me")).toBe(true);
  expect(turnJustCame("me", "me", "me")).toBe(false); // already yours
  expect(turnJustCame("me", "b", "me")).toBe(false);
  expect(turnJustCame(null, "me", undefined)).toBe(false); // no character
});

test("reader settings fall back safely and are applied to the page", () => {
  localStorage.setItem("chronoscroll.reader", "{broken");
  expect(readerStore.read()).toEqual({ theme: "dark", size: "normal", width: "normal" });
  localStorage.setItem("chronoscroll.reader", JSON.stringify({ theme: "neon", size: "large" }));
  expect(readerStore.read()).toEqual({ theme: "dark", size: "large", width: "normal" });
  const root = document.createElement("div");
  applyReader({ theme: "light", size: "large", width: "wide" }, root);
  expect(root.dataset.theme).toBe("light");
  expect(root.style.getPropertyValue("--read-size")).toBe("1.3rem");
  expect(root.style.getPropertyValue("--read-width")).toBe("92ch");
});

test("choosing a reading option is remembered", async () => {
  localStorage.clear();
  render(<ReaderSettings />);
  await userEvent.selectOptions(screen.getByLabelText("Theme"), "light");
  expect(document.documentElement.dataset.theme).toBe("light");
  expect(readerStore.read().theme).toBe("light");
  localStorage.clear();
  document.documentElement.removeAttribute("data-theme");
});

test("the token meter shows totals, the cached share and the last turn", () => {
  expect([0, 999, 1500, 12345, 2_500_000].map(compact)).toEqual(["0", "999", "1.5k", "12k", "2.5M"]);
  const turn = { input_tokens: 2700, output_tokens: 450 };
  const snapshot = {
    usage: { input: 10_000, output: 2_000, cached: 4_000, turns: 4 }, turns: [turn],
  } as unknown as Snapshot;
  const { container, rerender } = render(<TokenMeter snapshot={snapshot} />);
  expect(container.textContent).toContain("Tokens: 10k in / 2k out (40% cached)");
  expect(container.textContent).toContain("last turn 2.7k / 450");
  rerender(<TokenMeter snapshot={{ usage: { input: 0, output: 0, cached: 0, turns: 0 }, turns: [] } as unknown as Snapshot} />);
  expect(container.textContent).toBe(""); // nothing to show before the first model turn
});

test("only the host can pick the reply length, and the choice is sent", async () => {
  const calls: { url: string; method?: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    calls.push({ url, method: init.method, body: JSON.parse(String(init.body)) });
    return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
  }));
  const snapshot = { session: { id: "s1", reply_length: "normal" } } as unknown as Snapshot;
  const { container, rerender } = render(<ReplyLengthPicker snapshot={snapshot} token="t" isHost={false} />);
  expect(container.textContent).toBe("");
  rerender(<ReplyLengthPicker snapshot={snapshot} token="t" isHost />);
  await userEvent.selectOptions(screen.getByLabelText("Replies"), "short");
  await waitFor(() => expect(calls).toHaveLength(1));
  expect(calls[0]).toEqual({
    url: "/api/session/s1/reply-length", method: "PATCH", body: { reply_length: "short" },
  });
  vi.unstubAllGlobals();
});

test("only the host picks how often creatures appear, and the choice is sent", async () => {
  const calls: { url: string; method?: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    calls.push({ url, method: init.method, body: JSON.parse(String(init.body)) });
    return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
  }));
  const snapshot = { session: { id: "s1", encounters: "often" } } as unknown as Snapshot;
  const { container, rerender } = render(<EncounterPicker snapshot={snapshot} token="t" isHost={false} />);
  expect(container.textContent).toBe("");
  rerender(<EncounterPicker snapshot={snapshot} token="t" isHost />);
  const picker = screen.getByLabelText<HTMLSelectElement>("Encounters on the road");
  expect(picker.value).toBe("often");
  await userEvent.selectOptions(picker, "off");
  await waitFor(() => expect(calls).toHaveLength(1));
  expect(calls[0]).toEqual({
    url: "/api/session/s1/encounters", method: "PATCH", body: { encounters: "off" },
  });
  vi.unstubAllGlobals();
});

const storyTurn = (sequence: number) => ({
  id: `t${sequence}`, sequence, client_action_id: `a${sequence}`, character_id: "c1",
  action_text: `Action ${sequence}`, intent: { type: "free" }, log: [], narrative: `Story ${sequence}`,
  notices: [], provider_id: "p", model_id: "m", created_at: "",
});

test("turns merge by sequence without duplicates or gaps", () => {
  const merged = mergeTurns([storyTurn(3), storyTurn(4)], [storyTurn(2), storyTurn(3)]);
  expect(merged.map((t) => t.sequence)).toEqual([2, 3, 4]);
});

test("earlier turns load on request and stay when the snapshot window moves on", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(
    JSON.stringify({ turns: [storyTurn(1), storyTurn(2)], more: false }),
    { status: 200, headers: { "Content-Type": "application/json" } },
  )));
  const seat = { token: "t", playerId: "p", sessionId: "s1", title: "x" };
  const at = (...sequences: number[]) =>
    ({ turns: sequences.map(storyTurn) }) as unknown as Snapshot;
  const { result, rerender } = renderHook(
    ({ snapshot }) => useEarlierTurns(seat, snapshot), { initialProps: { snapshot: at(3, 4) } },
  );
  expect(result.current.canLoad).toBe(true);
  act(() => result.current.load());
  await waitFor(() => expect(result.current.turns.map((t) => t.sequence)).toEqual([1, 2, 3, 4]));
  expect(result.current.canLoad).toBe(false); // the server said there is no more
  rerender({ snapshot: at(4, 5) }); // turn 3 slid out of the snapshot
  expect(result.current.turns.map((t) => t.sequence)).toEqual([1, 2, 3, 4, 5]);
  vi.unstubAllGlobals();
});

test("the story offers earlier turns only when there are some", async () => {
  const load = vi.fn();
  const snapshot = { characters: [hero], former_characters: [], turns: [] } as unknown as Snapshot;
  const history = { turns: [storyTurn(5)], canLoad: true, loading: false, error: null, load };
  const { rerender } = render(<NarrativeLog snapshot={snapshot} activeTurn={null} history={history} />);
  await userEvent.click(screen.getByRole("button", { name: "Load earlier turns" }));
  expect(load).toHaveBeenCalledOnce();
  rerender(<NarrativeLog snapshot={snapshot} activeTurn={null} history={{ ...history, canLoad: false }} />);
  expect(screen.queryByRole("button", { name: "Load earlier turns" })).toBeNull();
});

test("dice lines take the server's tag, and old turns fall back to the wording", () => {
  const line = "Goblin 1 attacks Ada: d20 [17] +4 = 21 vs AC 16, hit. Ada takes 5 damage";
  expect(lineOutcome({ log: [line], log_outcomes: ["failed"] }, 0)).toBe("failed"); // bad for us
  expect(lineOutcome({ log: [line, "x"], log_outcomes: ["", ""] }, 0)).toBe("");
  expect(lineOutcome({ log: [line] }, 0)).toBe("passed"); // an old turn: the wording guess
});

test("the story downloads as a named Markdown file", () => {
  const create = vi.fn(() => "blob:story");
  const revoke = vi.fn();
  vi.stubGlobal("URL", { ...URL, createObjectURL: create, revokeObjectURL: revoke });
  const clicked: string[] = [];
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    clicked.push(this.download);
  });
  downloadText("crypt.md", "# Crypt\n");
  expect(clicked).toEqual(["crypt.md"]);
  expect(create).toHaveBeenCalledOnce();
  expect(revoke).toHaveBeenCalledWith("blob:story");
  expect(document.querySelector("a[download]")).toBeNull(); // the temporary link is gone
  click.mockRestore();
  vi.unstubAllGlobals();
});

test("a reply is shown while it is written and gives way to the finished turn", () => {
  const snapshot = (turns: object[]) =>
    ({ characters: [hero], former_characters: [], turns }) as unknown as Snapshot;
  const turn = { client_action_id: "a5", character_id: hero.id, action_text: "I search" };
  let state = gameReducer(initialState, { type: "turn_started", turn });
  const { container, rerender } = render(<NarrativeLog snapshot={snapshot([])} activeTurn={state.activeTurn} />);
  expect(container.textContent).toContain("is thinking");
  state = gameReducer(state, { type: "turn_draft", client_action_id: "a5", text: "The door gro" });
  state = gameReducer(state, { type: "turn_draft", client_action_id: "old", text: "Something else" });
  rerender(<NarrativeLog snapshot={snapshot([])} activeTurn={state.activeTurn} onStop={() => undefined} />);
  expect(container.textContent).toContain("The door gro");
  expect(container.textContent).toContain("is writing");
  expect(screen.getByRole("button", { name: "Stop this answer" })).toBeTruthy();
  // The snapshot with the finished turn comes a moment before "turn_finished".
  rerender(<NarrativeLog snapshot={snapshot([storyTurn(5)])} activeTurn={state.activeTurn} />);
  expect(container.textContent).toContain("Story 5");
  expect(container.textContent).not.toContain("The door gro");
  expect(gameReducer(state, { type: "turn_failed", turn, error: "x" }).activeTurn).toBeNull();
});

// --- lobby and remembered games -----------------------------------------------------

const seatOne = { token: "t1", playerId: "p1", sessionId: "s1", title: "The Sunken Vault" };
const seatTwo = { token: "t2", playerId: "p2", sessionId: "s2", title: "Ashes of Karn" };

test("the browser remembers several games, newest first, and forgets one on request", () => {
  localStorage.clear();
  seatStore.remember(seatOne);
  seatStore.remember(seatTwo);
  expect(seatStore.list().map((s) => s.title)).toEqual(["Ashes of Karn", "The Sunken Vault"]);
  seatStore.remember({ ...seatOne, token: "newer" }); // the same game is not listed twice
  expect(seatStore.list().map((s) => s.token)).toEqual(["newer", "t2"]);
  seatStore.forget("s2");
  expect(seatStore.list().map((s) => s.sessionId)).toEqual(["s1"]);
});

test("the single seat older versions kept is still offered, then folded into the list", () => {
  localStorage.clear();
  localStorage.setItem("chronoscroll.seat", JSON.stringify(seatOne));
  expect(seatStore.list()).toEqual([seatOne]);
  seatStore.remember(seatTwo);
  expect(localStorage.getItem("chronoscroll.seat")).toBeNull();
  expect(seatStore.list().map((s) => s.sessionId)).toEqual(["s2", "s1"]);
  localStorage.setItem("chronoscroll.seats", "{ not json");
  expect(seatStore.list()).toEqual([]); // damaged storage never breaks the lobby
});

test("a join code in the page address fills in the join form", () => {
  expect(codeFromAddress("?code=ab12cd34")).toBe("AB12CD34");
  expect(codeFromAddress("?code=<script>")).toBe("");
  expect(codeFromAddress("?code=" + "A".repeat(13))).toBe("");
  expect(codeFromAddress("")).toBe("");
  window.history.replaceState(null, "", "/?code=zk4m9q2x");
  render(<Lobby recent={[]} onResume={vi.fn()} onForget={vi.fn()} onJoined={vi.fn()} />);
  expect((screen.getByLabelText("Join code") as HTMLInputElement).value).toBe("ZK4M9Q2X");
  window.history.replaceState(null, "", "/");
});

test("the lobby lists remembered games and asks before forgetting one", async () => {
  localStorage.clear();
  const onResume = vi.fn();
  const onForget = vi.fn();
  render(<Lobby recent={[seatTwo, seatOne]} onResume={onResume} onForget={onForget}
    onJoined={vi.fn()} />);
  await userEvent.click(screen.getByLabelText("Resume The Sunken Vault"));
  expect(onResume).toHaveBeenCalledWith(seatOne);
  await userEvent.click(screen.getByLabelText("Forget Ashes of Karn"));
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(onForget).not.toHaveBeenCalled();
  await userEvent.click(screen.getByLabelText("Forget Ashes of Karn"));
  await userEvent.click(screen.getByRole("button", { name: "Forget" }));
  expect(onForget).toHaveBeenCalledWith(seatTwo);
});

test("creating a game shows what is happening and is not clickable twice", async () => {
  localStorage.clear();
  let finish: (value: unknown) => void = () => {};
  vi.stubGlobal("fetch", vi.fn(() => new Promise((resolve) => { finish = resolve; })));
  render(<Lobby recent={[]} onResume={vi.fn()} onForget={vi.fn()} onJoined={vi.fn()} />);
  await userEvent.type(screen.getByLabelText("Your name"), "Mira");
  await userEvent.type(screen.getByLabelText("Adventure title"), "Vault");
  await userEvent.click(screen.getByRole("button", { name: "Create game" }));
  const working = await screen.findByRole("button", { name: "Creating…" });
  expect((working as HTMLButtonElement).disabled).toBe(true);
  finish({ ok: false, status: 500, json: async () => ({ detail: "nope" }) });
  expect(await screen.findByRole("alert")).toBeTruthy();
});

test("the time left is counted down, and read out only once", () => {
  vi.useFakeTimers();
  try {
    const clock = { seconds: 60, left: 60, paused: false, until: Date.now() + 60_000 };
    const { rerender } = render(<CombatStrip snapshot={fightOn} clock={clock} />);
    const time = screen.getByRole("timer");
    expect(time.textContent).toBe("1:00");
    act(() => vi.advanceTimersByTime(44_000));
    expect(time.textContent).toBe("0:16");
    expect(screen.getByRole("status").textContent).toBe("");
    act(() => vi.advanceTimersByTime(1_000));
    const said = screen.getByRole("status").textContent;
    expect(said).toBe("15 seconds left for this turn");
    act(() => vi.advanceTimersByTime(60_000));
    expect(time.textContent).toBe("0:00"); // never below: the server decides when it is over
    expect(screen.getByRole("status").textContent).toBe(said);
    rerender(<CombatStrip snapshot={fightOn} clock={{ ...clock, paused: true }} />);
    expect(screen.getByText("Timer paused")).toBeTruthy();
    expect(screen.queryByRole("timer")).toBeNull();
    rerender(<CombatStrip snapshot={fightOn} clock={null} />);
    expect(screen.queryByText("Timer paused")).toBeNull();
  } finally {
    vi.useRealTimers();
  }
});

test("a lost connection takes the clock away until the server says more", () => {
  const clock = { seconds: 60, left: 60, paused: false, until: 1 };
  const ticking = gameReducer(initialState, { type: "turn_clock", clock });
  expect(ticking.clock).toBe(clock);
  expect(gameReducer(ticking, { type: "status", status: "closed" }).clock).toBeNull();
  expect(gameReducer(ticking, { type: "turn_clock", clock: null }).clock).toBeNull();
});

test("only the host sets the turn timer", async () => {
  const calls = stubCalls();
  const snapshot = { session: { id: "s1", turn_seconds: 0 } } as unknown as Snapshot;
  const { container, rerender } = render(<TurnTimerPicker snapshot={snapshot} token="t" isHost={false} />);
  expect(container.firstChild).toBeNull();
  rerender(<TurnTimerPicker snapshot={snapshot} token="t" isHost />);
  await userEvent.selectOptions(screen.getByLabelText("Turn timer"), "2 minutes");
  expect(calls).toEqual([["/api/session/s1/turn-timer", "PATCH", { seconds: 120 }]]);
});

test("the first round marks who is surprised", () => {
  const fight = fighting(0);
  const id = fight.encounter.order![0].id;
  fight.encounter = { ...fight.encounter, round: 1, surprised: [id] };
  const view = () => (
    <Encounter snapshot={fight} token="t" character={hero} isHost={false} disabled={false} />
  );
  const { rerender } = render(view());
  expect(screen.getAllByText("surprised")).toHaveLength(1);
  fight.encounter = { ...fight.encounter, round: 2 };
  rerender(view());
  expect(screen.queryByText("surprised")).toBeNull();
});
