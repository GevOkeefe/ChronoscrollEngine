import { useCallback, useState } from "react";

export type Ability = "str" | "dex" | "con" | "int" | "wis" | "cha";
export const ABILITIES: Ability[] = ["str", "dex", "con", "int", "wis", "cha"];

export interface Item {
  id: string;
  name: string;
  quantity: number;
  item_type: string;
  properties: Record<string, string>;
  description?: string;
  /** What its magic does in this game, in one line. */
  works?: string;
  worn?: boolean;
  /** Where it is worn; "" cannot be. */
  place?: string;
  attunes?: boolean;
  /** What a cursed item does to its wearer, once that has come to light. */
  curse?: string;
  /** What it takes to copy this scroll into a spellbook, for those who can. */
  copy?: { price_gp: number; dc: number } | null;
  /** The spell on a scroll, and why this character cannot read it. */
  scroll?: string;
  cannot_read?: string;
  /** Why this character can never wear it. */
  cannot_wear?: string;
  charges?: {
    max: number; left: number;
    casts: { spell: string; cost: number; most: number }[];
    /** A weapon spends them when it slays; nobody uses it for that. */
    by_itself?: boolean;
    /** Charges that one hit with this weapon can spend. */
    on_hit: number;
  } | null;
}

export interface Resource {
  key: string;
  name: string;
  max: number;
  left: number;
  points: boolean;
  recharge: string;
}

export interface ClassAbility {
  key: string;
  name: string;
  resource: string;
  action: string;
  description: string;
  target: string;
  needs_slot: boolean;
  needs_amount: boolean;
  fight_only: boolean;
}

export interface AbilityUse {
  ability: string;
  target_id: string;
  slot: number;
  amount: number;
  /** Lay on Hands: end a disease or poison instead of healing. */
  cure?: boolean;
}

export type ReactionMode = "off" | "auto" | "ask";

export interface ReactionSetting {
  key: string;
  name: string;
  about: string;
  cost: string;
  mode: ReactionMode;
  modes: ReactionMode[];
}

export interface Character {
  resources?: Resource[];
  abilities_available?: ClassAbility[];
  effects?: Record<string, string>;
  initiative?: number;
  speed?: number;
  passive_perception?: number;
  attacks?: { name: string; to_hit: number; damage: string; mastery: string; strikes?: number }[];
  attacks_per_action?: number;
  spellcasting?: { ability: string; save_dc: number; attack: number } | null;
  proficiencies?: { armor: string[]; weapons: string; saves: string[] };
  id: string;
  player_id: string;
  name: string;
  class_name: string;
  class_label: string;
  level: number;
  abilities: Record<Ability, number>;
  /** Ability scores with what is worn. */
  scores?: Record<Ability, number>;
  /** How many worn items are attuned, and how many can be. */
  attuned?: [number, number];
  modifiers: Record<Ability, number>;
  saving_throws: Record<Ability, number>;
  skills: Record<string, number>;
  proficient_skills: string[];
  proficiency_bonus: number;
  race: string;
  race_label: string;
  subrace_label: string;
  subclass_label: string;
  subrace?: string;
  subclass?: string;
  alignment?: string;
  gender?: string;
  languages?: string[];
  background_label: string;
  alignment_label: string;
  language_labels: string[];
  traits: string[];
  spells: string[];
  masteries: string[];
  gold_cp: number;
  caster: string;
  feat: string;
  feat_label: string;
  feat_description: string;
  feat_spells: string[];
  feat_cast_used: boolean;
  xp: number;
  next_level_xp: number | null;
  level_up: {
    level: number;
    /** Ability Score Improvement points this level brings (2 at level 4). */
    ability_points?: number;
    cantrips: number;
    spells: number;
    cantrip_options: string[];
    spell_options: string[];
  } | null;
  hp: number;
  max_hp: number;
  temp_hp: number;
  /** A d20 they may roll again, given for good play. */
  heroic_inspiration?: boolean;
  /** What they can do out of turn, and whether the server asks first. */
  reactions?: ReactionSetting[];
  /** With lycanthropy: the beast, and whether it can come out now. */
  beast?: { kind: string; changed: boolean; ready: boolean };
  /** Up in the air, out of reach of what can neither fly nor shoot. */
  flying?: boolean;
  /** What could cut a web, while one holds somebody. */
  web_cutters?: { name: string; item?: string; spell?: string }[];
  /** What was chosen among the class features, by choice. */
  features?: Record<string, string[]>;
  /** What is still to be chosen. */
  choices?: {
    key: string; label: string; about: string; count: number;
    options: { key: string; label: string; text: string }[];
  }[];
  /** Spells cast on oneself without a slot. */
  at_will?: string[];
  /** Spells an invocation still lets them cast today, with a slot. */
  daily_spells?: string[];
  /** What can be given up for something else at this level. Spells are bare keys. */
  swaps?: {
    key: "spell" | "invocations";
    out: { key: string; label?: string; text?: string }[];
    into: { key: string; label?: string; text?: string }[];
  }[];
  /** Extras the player adds to an action: reckless, stunning_strike, fast_hands. */
  talents?: string[];
  armor_class: number;
  hit_die: number;
  hit_dice_remaining: number;
  spell_slots: Record<string, { max: number; used: number }>;
  conditions: string[];
  status: "ok" | "dying" | "stable" | "dead";
  death_successes: number;
  death_failures: number;
  items: Item[];
}

export interface Enemy {
  id: string;
  monster: string;
  name: string;
  armor_class: number;
  hp: number;
  max_hp: number;
  /** Spell slots spent, by level, for creatures that cast. */
  slots_used?: Record<string, number>;
  /** It keeps its distance, until somebody attacks it hand to hand. */
  shoots?: boolean;
  /** It hides: nothing of the party's reaches it until somebody finds it. */
  out_of_sight?: boolean;
  /** It is on the Ethereal Plane: out of reach, and no search finds it. */
  ethereal?: boolean;
  /** The character whose body it is in. Armor Class and hit points are then the body's. */
  possesses?: string;
  /** Attacks on it have disadvantage until it attacks, even once it was found. */
  invisible?: boolean;
}

export const LIGHTS = { sun: "Daylight", lit: "Lamps or moonlight", dark: "Dark" };
export type Light = keyof typeof LIGHTS;

/** Why a character has some of their conditions, and what ends them. */
export interface Affliction {
  target_id: string;
  /** The creature that caused it, or "". */
  source_id?: string;
  source: string;
  conditions: string[];
  /** The ability of a new saving throw after each turn, or "". */
  ability: string;
  dc: number;
  escape_dc: number;
  /** A creature's web, which can also be cut. */
  clings?: boolean;
  lasts: "fight" | "hour" | "day" | "cured";
  /** The spell a creature cast to cause it, or "". */
  spell?: string;
  /** Harm that lasts, or "". */
  harm?: "" | "drain" | "weaken" | "stone" | "wound" | "disease" | "curse" | "poison";
  /** What it is called: "mummy rot". */
  name?: string;
  /** What a wound or poison costs each turn. */
  dice?: string;
  drained?: number;
  weakened?: number;
  unhealing?: "" | "all" | "natural";
  hinders?: boolean;
  /** A charm: whether any harm allows a new save, or only what others do. "" is no charm. */
  rouses?: "" | "any" | "others";
}

/** What lasting harm does, in short sentences. */
export function harmNotes(a: Affliction): string[] {
  const bleeding = a.dice && (a.harm === "wound" || a.harm === "poison");
  return [
    a.drained ? `Maximum HP lowered by ${a.drained}` : "",
    a.weakened ? `Strength lowered by ${a.weakened}` : "",
    bleeding ? `Costs ${a.dice} HP each turn` : "",
    a.unhealing === "all" ? "No healing" : a.unhealing === "natural" ? "Only magic heals" : "",
    a.hinders ? "Disadvantage on checks and Wisdom saves" : "",
  ].filter(Boolean);
}

/** The words that say how an affliction ends. */
export function wayOut(affliction: Affliction): string {
  if (affliction.rouses) {
    const harm = affliction.rouses === "others" ? "when somebody else harms you" : "whenever you are harmed";
    return `You will not harm it. WIS save after each turn, ${harm}, and when an ally shakes you`;
  }
  if (affliction.name === "Possession") {
    return "Until your body is beaten down (you are knocked out, not dying), a cleric turns it or nobody else is left to fight";
  }
  if (affliction.harm === "stone" && affliction.ability) {
    return "A CON save after your next turn decides";
  }
  if (affliction.harm === "wound") {
    return `Stanch it with a Medicine check (DC ${affliction.dc}), or by healing magic`;
  }
  if (affliction.lasts === "cured") {
    const cure = affliction.harm === "curse" ? "Remove Curse" : "Lesser Restoration";
    return `${cure}, or a CON save (DC ${affliction.dc}) each long rest`;
  }
  if (affliction.spell === "sleep") return "Until harmed or shaken awake";
  if (affliction.escape_dc) {
    return `Break free: DC ${affliction.escape_dc}${affliction.clings ? ", or somebody cuts it with a blade or fire" : ""}`;
  }
  if (affliction.ability) return `${affliction.ability.toUpperCase()} save after each turn`;
  if (affliction.lasts === "fight") return "Until the fight is over";
  return affliction.lasts === "day" ? "Until a long rest" : "Until a rest";
}

export interface Turn {
  id: string;
  sequence: number;
  client_action_id: string;
  character_id: string | null; // null: the human Dungeon Master's own entry
  action_text: string;
  /** `untold`: the story of it follows when the turn is over. */
  intent: { type: string; untold?: boolean };
  log: string[];
  /** One tag per log line from the party's side: "passed", "failed" or "". */
  log_outcomes?: string[];
  narrative: string;
  notices: string[];
  provider_id: string;
  model_id: string;
  input_tokens?: number;
  output_tokens?: number;
  cached_tokens?: number;
  created_at: string;
}

export interface Player {
  linked?: boolean; // saved to an account
  id: string;
  display_name: string;
  is_host: boolean;
}

export interface RestProposal {
  kind: "short" | "long" | "flee" | "surrender" | "negotiate" | "travel";
  approach: string;
  /** Where to, if the party means to travel. */
  place?: string;
  /** How long that takes, and whether magic takes them there at once. */
  hours?: number;
  teleport?: boolean;
  proposed_by: string;
  plans: Record<string, { activity: string; hit_dice: number; ready: boolean }>;
}

export type JournalKind = "people" | "places" | "quests";

/** What the story established, kept by the server and read by the AI Dungeon Master. */
export type Journal = { summary: string }
  & Record<JournalKind, { name: string; note: string; done: boolean }[]>;

/** The kinds of place the game knows, as the server calls them. */
export const PLACES = {
  settlement: "Village or town", road: "Road or open country", forest: "Forest",
  underground: "Underground", ruins: "Ruins or graves", mountains: "Mountains or hills",
  swamp: "Swamp", water: "Water or shore", desert: "Desert", snow: "Snow and ice",
};
export type PlaceKind = keyof typeof PLACES;

export interface KnownPlace {
  kind: PlaceKind;
  name: string;
  /** Where it is drawn on the map. */
  x?: number;
  y?: number;
  /** How far it is from where the party is now, on foot. */
  hours?: number;
}

export interface Road { between: [string, string]; hours: number }

export interface Snapshot {
  version: number;
  session: {
    id: string; title: string; join_code: string; provider_id: string; model_id: string;
    dm_player_id?: string | null;
    reply_length?: "short" | "normal" | "long";
    encounters?: "off" | "sometimes" | "often";
    journal_on?: boolean;
    turn_seconds?: number;
  };
  players: Player[];
  characters: Character[];
  former_characters: { id: string; name: string }[];
  encounter: {
    enemies: Enemy[];
    afflictions?: Affliction[];
    order?: { id: string; side: "party" | "enemy"; initiative: number }[];
    current?: number;
    round?: number;
    manual?: boolean;
    /** By whoever is acting now. */
    bonus_used?: boolean;
    extra_actions?: number;
    /** The action is taken, and the turn is open for one of `bonus_options`. */
    acted?: boolean;
    bonus_options?: string[];
    /** Whose reaction is spent in this round. */
    reacted?: string[];
    awaiting?: string | null;
    /** Stealth rolled before a fight, by character. */
    stealth?: Record<string, number>;
    /** Whom the first round caught off guard: characters and creatures. */
    surprised?: string[];
  };
  rest: RestProposal | null;
  loot: {
    items: { id: string; name: string; quantity: number; description?: string; works?: string; curse?: string }[];
    gold_cp: number;
    bodies: string[];
    search_blocked: string | null;
  };
  turns: Turn[];
  /** What the model has used in this game so far. */
  usage?: { input: number; output: number; cached: number; turns: number };
  journal?: Journal;
  /** Where the party is; null while the game does not know. */
  place?: { kind: PlaceKind; name: string; light?: Light } | null;
  /** In the dark: who carries a light, whether it is out, and who sees nothing now. */
  light?: { bearer: string; doused: boolean; blind: string[] } | null;
  /** The named places it has been to, the latest first, and the ways between them. */
  places?: KnownPlace[];
  roads?: Road[];
  /** What time it is in the story. */
  clock?: { day: number; time: string; part: string };
  companions?: Companion[];
  spells?: ActiveSpell[];
  chat?: ChatMessage[];
}

/** A spell at work on characters or enemies. */
export interface ActiveSpell {
  spell: string;
  name: string;
  tag: string;
  about: string;
  caster_id: string;
  /** The caster's name if a creature cast it. */
  caster?: string;
  targets: string[];
  concentration: boolean;
  helps: boolean;
  /** How many images Mirror Image has left. */
  left?: number | null;
  /** What it takes its caster to strike again, and whether that is possible yet. */
  again?: "" | "action" | "bonus";
  ready?: boolean;
  /** It goes on hurting the same creature. */
  bound?: boolean;
}

export interface Companion {
  id: string;
  owner_id: string;
  monster: string;
  creature: string;
  name: string;
  kind: string;
  hp: number;
  max_hp: number;
  armor_class: number;
  can_attack: boolean;
  attacks: string[];
  command: { action: string; target_id: string } | null;
}

export interface ChatMessage {
  id: number;
  player_id: string;
  name: string;
  text: string;
  created_at: string;
}

/** A private message between the human Dungeon Master and one player. */
export interface Whisper extends ChatMessage {
  to_player_id: string;
  to_name: string;
}

type Bonuses = Partial<Record<Ability, number>>;

interface Origin {
  key: string;
  label: string;
  trait: string;
  bonuses: Bonuses;
  skills: string[];
  languages: string[];
  extra_languages: number;
}

/** A passage from the rules reference. */
export interface Note {
  name: string;
  text: string;
}

export interface Rules {
  skills: Record<string, Ability>;
  max_level: number;
  max_roll_sets: number;
  budget_cp: number;
  classes: Record<string, {
    label: string;
    hit_die: number;
    summary: string;
    skill_count: number;
    skill_options: string[];
    armor: string[];
    weapons: string[];
    caster: string;
    cantrips: number[];
    prepared: number[];
    max_spell_level: number[];
    mastery_count: number;
    languages: string[];
    /** Suggested picks, in order of preference. */
    preset?: {
      abilities: Ability[]; skills: string[]; masteries: string[];
      cantrips: string[]; spells: string[]; gear: Record<string, number>;
    };
  }>;
  subclasses: Record<string, {
    key: string; label: string; class_name: string; feature: string; skills: string[];
    spells: string[];
    /** Training in armor besides the class's. */
    armor?: string[];
    /** The spells it has brought by each level. */
    taught?: string[][];
  }>;
  races: Record<string, Origin & { subraces: Record<string, Origin> }>;
  backgrounds: Record<string, {
    label: string; skills: string[]; extra_languages: number; feature: string; feat: string;
  }>;
  feats: Record<string, {
    label: string; description: string; spell_list: string;
    cantrips: number; level_one_spells: number; skill_picks: number;
  }>;
  feat_abilities: Ability[];
  languages: Record<string, string>;
  secret_languages: string[];
  alignments: Record<string, string>;
  masteries: Record<string, string>;
  shop: Record<string, {
    key: string; name: string; item_type: string; cost_cp: number;
    properties: Record<string, string | number | boolean | null>;
  }>;
  spells: Record<string, {
    key: string; name: string; level: number; kind: string; area: boolean; classes: string[];
    description?: string;
    /** For spells that last: who they are cast on, what they do, how quickly. */
    aim?: "" | "self" | "ally" | "other" | "enemy" | "any";
    effect?: string;
    bonus_action?: boolean;
    /** Cast by the server when it helps, never as an action. */
    reaction?: boolean;
    /** Effects the caster chooses from; the choice also decides who can be the target. */
    choices?: { key: string; label: string; aim: "ally" | "enemy"; effect: string }[];
  }>;
  summons?: Record<string, {
    note: string; in_combat: boolean; forms: { key: string; name: string }[];
    /** More of them for a warlock of the Chain. */
    pact_forms?: { key: string; name: string }[];
  }>;
  allies?: { key: string; name: string }[];
  monsters?: Record<string, string>;
  monster_stats?: Record<string, {
    cr: number; hp: number; ac: number;
    /** Spell slots by level, for creatures that cast with them. */
    slots?: Record<string, number>;
  }>;
  conditions?: string[];
  skill_descriptions?: Record<string, string>;
  condition_descriptions?: Record<string, string>;
  ability_descriptions?: Record<string, string>;
  alignment_descriptions?: Record<string, string>;
  language_descriptions?: Record<string, string>;
  race_notes?: Record<string, string>;
  race_traits?: Record<string, Note[]>;
  subrace_traits?: Record<string, Note[]>;
  class_features?: Record<string, (Note & { level: number })[]>;
  subclass_features?: Record<string, (Note & { level: number })[]>;
}

export interface ProviderInfo {
  id: string;
  label: string;
  available: boolean;
  error: string | null;
  models: { id: string; label: string }[];
}

export interface Intent {
  type: "free" | "check" | "attack" | "cast" | "use_item" | "death_save" | "pass" | "escape" | "wake" | "stanch" | "cut" | "again" | "change" | "ready" | "end";
  /** What sets off a readied action. */
  trigger?: "attacks" | "casts" | "appears";
  skill?: string;
  save?: boolean;
  group?: boolean;
  target_id?: string;
  item?: string;
  spell?: string;
  /** The effect chosen, for a spell that offers several. */
  choice?: string;
  slot_level?: number;
  smite?: number;
  reckless?: boolean;
  stunning?: boolean;
  metamagic?: string;
  second_target_id?: string;
  charges?: number;
  /** An arrow of slaying, shot from the bow. */
  arrow?: string;
}

export interface Seat {
  token: string;
  playerId: string;
  sessionId: string;
  title: string;
}

export interface Joined {
  token: string;
  player_id: string;
  state: Snapshot;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

function describe(detail: unknown, status: number): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d) => `${(d.loc ?? []).slice(1).join(".")}: ${d.msg ?? "invalid"}`)
      .join("; ");
  }
  return `Request failed (${status})`;
}

export interface Login {
  token: string;
  username: string;
}

const ACCOUNT_KEY = "chronoscroll.account";

/** The logged-in account, remembered by this browser until logging out. */
export const accountStore = {
  read(): Login | null {
    try {
      return JSON.parse(localStorage.getItem(ACCOUNT_KEY) ?? "null");
    } catch {
      return null;
    }
  },
  save: (login: Login) => localStorage.setItem(ACCOUNT_KEY, JSON.stringify(login)),
  clear: () => localStorage.removeItem(ACCOUNT_KEY),
};

const SEATS_KEY = "chronoscroll.seats";
const LAST_SEAT_KEY = "chronoscroll.seat"; // older versions kept only one seat here
const MAX_SEATS = 8;

function readJson<T>(raw: string | null, fallback: T): T {
  try {
    return (JSON.parse(raw ?? "null") as T | null) ?? fallback;
  } catch {
    return fallback;
  }
}

const isSeat = (value: unknown): value is Seat => {
  const seat = value as Partial<Seat> | null;
  return Boolean(seat) && ["token", "playerId", "sessionId", "title"]
    .every((key) => typeof seat![key as keyof Seat] === "string");
};

/** The games this browser can go back to, newest first. A seat is only a key to a game
 * that lives on the server, so forgetting one here does not remove the player. */
export const seatStore = {
  list(): Seat[] {
    const seats = readJson<unknown[]>(localStorage.getItem(SEATS_KEY), []).filter(isSeat);
    const old = readJson<unknown>(localStorage.getItem(LAST_SEAT_KEY), null);
    if (isSeat(old) && !seats.some((s) => s.sessionId === old.sessionId)) seats.push(old);
    return seats;
  },
  remember(seat: Seat) {
    const others = seatStore.list().filter((s) => s.sessionId !== seat.sessionId);
    localStorage.setItem(SEATS_KEY, JSON.stringify([seat, ...others].slice(0, MAX_SEATS)));
    localStorage.removeItem(LAST_SEAT_KEY); // now part of the list
  },
  forget(sessionId: string) {
    const rest = seatStore.list().filter((s) => s.sessionId !== sessionId);
    localStorage.setItem(SEATS_KEY, JSON.stringify(rest));
    localStorage.removeItem(LAST_SEAT_KEY);
  },
};

export async function api<T>(
  path: string,
  options: { method?: string; body?: unknown; token?: string } = {},
): Promise<T> {
  const headers: Record<string, string> = {};
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (options.token) headers.Authorization = `Bearer ${options.token}`;
  // The account matters only where seats are made, saved or resumed.
  const account = /^\/(account|session\/(new|join))/.test(path) ? accountStore.read() : null;
  if (account) headers["X-Account-Token"] = account.token;
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method: options.method ?? (options.body === undefined ? "GET" : "POST"),
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
  } catch {
    throw new ApiError("Cannot reach the server", 0);
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(describe(data?.detail, response.status), response.status);
  return data as T;
}

/** Runs a request and surfaces its error. Resolves to false if it failed. */
export function useRequest() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async (work: () => Promise<unknown>): Promise<boolean> => {
    setBusy(true);
    setError(null);
    try {
      await work();
      return true;
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : "Something went wrong");
      return false;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, run };
}

/** crypto.randomUUID needs HTTPS, which LAN games do not have. */
export function newActionId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export const label = (key: string) =>
  key.replaceAll("_", " ").replace(/^\w/, (c) => c.toUpperCase());

/** Copper pieces shown as gold, silver and copper. */
export function coins(copper: number): string {
  if (copper < 0) return `-${coins(-copper)}`;
  const parts = [
    [Math.floor(copper / 100), "gp"],
    [Math.floor((copper % 100) / 10), "sp"],
    [copper % 10, "cp"],
  ].filter(([amount]) => amount);
  return parts.map(([amount, unit]) => `${amount} ${unit}`).join(" ") || "0 gp";
}

/** Whether an action still waits for a human Dungeon Master's answer. */
export const awaitsAnswer = (turn: Turn) =>
  !turn.narrative && Boolean(turn.character_id) && !turn.intent?.untold && turn.intent?.type !== "end";

/** Id of whoever's turn it is in combat, or null when nobody is fighting. */
export function activeTurnId(snapshot: Snapshot): string | null {
  const { enemies, order = [], current = 0 } = snapshot.encounter;
  return enemies.some((e) => e.hp > 0) ? (order[current]?.id ?? null) : null;
}

export const signed = (value: number) => (value >= 0 ? `+${value}` : `${value}`);

/** Save text as a file in the browser's downloads. */
export function downloadText(filename: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

/** What a spell is, in a word or two, for lists to choose from. */
export function spellHint(spell: Rules["spells"][string]): string {
  if (spell.reaction) return "reaction";
  return { utility: "story effect", boon: "helps", hinder: "hinders" }[spell.kind] ?? spell.kind;
}
