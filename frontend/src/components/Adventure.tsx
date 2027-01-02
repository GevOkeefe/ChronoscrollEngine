import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from "react";
import {
  ABILITIES, ApiError, activeTurnId, api, awaitsAnswer, label, newActionId,
  type Character, type Intent, type Rules, type Seat, type Snapshot, type Turn,
} from "../api";
import { usable } from "./Bag";
import { BonusAbilities, TurnMarks } from "./BonusActions";
import { Select } from "./Select";
import type { EarlierTurns } from "../useEarlierTurns";
import type { ActiveTurn } from "../useGameSocket";

/** How a dice line went, for its colour: the server's tag, or a guess for turns saved before tags. */
export function lineOutcome(turn: Pick<Turn, "log" | "log_outcomes">, index: number): string {
  const tags = turn.log_outcomes;
  if (tags && tags.length === turn.log.length) return tags[index];
  return guessOutcome(turn.log[index]);
}

function guessOutcome(line: string): string {
  if (/\b(miss|failure|fails|caught)\b/.test(line)) return "failed";
  return /\b(critical hit|hit|success|succeeds|regains|clear)\b/.test(line) ? "passed" : "";
}

/** The name under entries that the game itself has written. */
const GAME = "the game";
const teller = (turns: Turn[], index: number) =>
  turns.slice(0, index).reverse().find((t) => t.model_id !== GAME)?.model_id;

export function NarrativeLog({ snapshot, activeTurn, onStop, history }: {
  snapshot: Snapshot;
  activeTurn: ActiveTurn | null;
  /** Older turns, loaded on request; without it only the snapshot's turns are shown. */
  history?: EarlierTurns;
  /** Given to the host only: stops an answer that is taking too long. */
  onStop?: () => void;
}) {
  const log = useRef<HTMLDivElement>(null);
  // Follow new text only while the reader is at the bottom; otherwise leave them be.
  const following = useRef(true);
  const [behind, setBehind] = useState(false);
  const turns = history?.turns ?? snapshot.turns;
  // Where the reader was, measured from the bottom, so older text added above does not move them.
  const anchor = useRef<number | null>(null);
  const nameOf = (id: string) =>
    [...snapshot.characters, ...(snapshot.former_characters ?? [])].find((c) => c.id === id)
      ?.name ?? "Someone";

  const toLatest = () => {
    const el = log.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
    following.current = true;
    setBehind(false);
  };
  const onScroll = () => {
    const el = log.current;
    if (!el) return;
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 48;
    following.current = atBottom;
    if (atBottom) setBehind(false);
  };
  const newest = turns[turns.length - 1]?.sequence;
  // The finished turn arrives just before the word that it is finished: never show both.
  const pending = activeTurn
    && !turns.some((t) => t.client_action_id === activeTurn.client_action_id);
  useEffect(() => {
    if (following.current) toLatest();
    else setBehind(true);
  }, [newest, activeTurn]);
  const oldest = turns[0]?.sequence;
  useLayoutEffect(() => {
    const el = log.current;
    if (el && anchor.current !== null) el.scrollTop = el.scrollHeight - anchor.current;
    anchor.current = null;
  }, [oldest]);
  const loadEarlier = () => {
    const el = log.current;
    if (el) anchor.current = el.scrollHeight - el.scrollTop;
    history?.load();
  };

  return (
    <div className="log panel" ref={log} onScroll={onScroll} aria-live="polite">
      {history?.canLoad && (
        <button type="button" className="quiet" disabled={history.loading} onClick={loadEarlier}>
          {history.loading ? "Loading…" : "Load earlier turns"}
        </button>
      )}
      {history?.error && <p className="error" role="alert">{history.error}</p>}
      {turns.length === 0 && !activeTurn && (
        <p className="subtitle">Your story begins with your first action.</p>
      )}
      {turns.map((turn, index) => (
        <article key={turn.id}>
          {/* The end of a turn tells what stands above it already. */}
          {turn.character_id && turn.action_text && turn.intent?.type !== "end" && (
            <p className="action">
              {!["rest", "travel", "encounter", "skip"].includes(turn.intent?.type) && (
                <strong>{nameOf(turn.character_id)}: </strong>
              )}
              {turn.action_text}
            </p>
          )}
          {turn.log.length > 0 && (
            <ul className="dice-log">
              {turn.log.map((line, index) => (
                <li key={index} className={lineOutcome(turn, index)}>{line}</li>
              ))}
            </ul>
          )}
          {turn.narrative ? (
            <p className="narrative">{turn.narrative}</p>
          ) : awaitsAnswer(turn) && (
            <p className="subtitle">Waiting for the Dungeon Master&hellip;</p>
          )}
          {turn.notices.map((notice) => <p key={notice} className="notice">{notice}</p>)}
          {/* Named once, and again only when the model changes. */}
          {turn.model_id !== GAME && turn.model_id !== teller(turns, index) && (
            <small>DM: {turn.model_id}</small>
          )}
        </article>
      ))}
      {pending && activeTurn && (
        <article className="pending">
          <p className="action">
            <strong>{nameOf(activeTurn.character_id)}:</strong> {activeTurn.action_text}
          </p>
          {/* Not read out bit by bit: the finished turn is announced instead. */}
          {activeTurn.draft && <p className="narrative" aria-live="off">{activeTurn.draft}</p>}
          <p>
            The Dungeon Master is {activeTurn.draft ? "writing" : "thinking"}&hellip;{" "}
            {onStop && (
              <button type="button" className="quiet" onClick={onStop}>Stop this answer</button>
            )}
          </p>
        </article>
      )}
      {behind && (
        <button type="button" className="jump-latest" onClick={toLatest}>
          New text below &darr;
        </button>
      )}
    </div>
  );
}

/** What the list offers: the server's actions, and a Perception check under its own name. */
type Kind = Intent["type"] | "search";
const KINDS: [Kind, string][] = [
  ["free", "Describe freely"],
  ["check", "Skill or ability check"],
  ["attack", "Attack"],
  ["cast", "Cast a spell"],
  ["use_item", "Use an item"],
];

/** Conditions that take a turn away; the server decides, this only explains. */
const INCAPACITATING = ["incapacitated", "paralyzed", "petrified", "stunned", "unconscious"];

/** A request from elsewhere on the page to fill in the action bar. `n` makes each one new. */
export interface Shortcut {
  n: number;
  kind: Intent["type"];
  choice?: Record<string, string>;
  text?: string;
}

interface ActionProps {
  seat: Seat;
  rules: Rules;
  snapshot: Snapshot;
  character: Character;
  dmBusy: boolean;
  offline: boolean;
  shortcut?: Shortcut | null;
}

export function ActionBar(
  { seat, rules, snapshot, character, dmBusy, offline, shortcut }: ActionProps,
) {
  const [text, setText] = useState("");
  const [kind, setKind] = useState<Kind>("free");
  const [choice, setChoice] = useState<Record<string, string>>({});
  const form = useRef<HTMLFormElement>(null);

  // The sheet can pre-fill the bar ("Cast this", "Use this"); the player still confirms.
  useEffect(() => {
    if (!shortcut) return;
    setKind(shortcut.kind);
    setChoice((previous) => ({ ...previous, ...shortcut.choice }));
    if (shortcut.text !== undefined) setText(shortcut.text);
    form.current?.scrollIntoView?.({ behavior: "smooth", block: "nearest" });
    form.current?.querySelector("textarea")?.focus();
  }, [shortcut]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Resending the same action reuses its id, so the server applies it only once.
  const attempt = useRef<{ payload: string; id: string } | null>(null);

  const enemies = snapshot.encounter.enemies.filter((e) => e.hp > 0);
  const charms = (snapshot.encounter.afflictions ?? []).filter((a) => a.target_id === character.id && a.rouses);
  // Nobody reaches a creature that hides, or harms the one that has charmed them.
  const hiding = enemies.some((e) => e.out_of_sight && !e.ethereal);
  const foes = enemies.filter((e) => !e.out_of_sight && !charms.some((a) => a.source_id === e.id));
  const weapons = character.items.filter((i) => i.item_type === "weapon");
  const usables = usable(character.items);
  const atWill = character.at_will ?? [];
  const talents = character.talents ?? [];
  const left = (key: string) => (character.resources ?? []).find((r) => r.key === key)?.left ?? 0;
  // The action is taken: only what a bonus action allows is left of this turn.
  const open = Boolean(snapshot.encounter.acted) && activeTurnId(snapshot) === character.id;
  const canQuicken = Boolean(character.features?.metamagic?.includes("quickened")) && left("sorcery") >= 2;
  const bonusSpell = (key: string) => Boolean(rules.spells[key]?.bonus_action);
  const spells = [...new Set([
    ...character.spells, ...character.feat_spells, ...atWill, ...(character.daily_spells ?? []),
  ])].filter((key) => !rules.spells[key]?.reaction && (!open || bonusSpell(key) || canQuicken));
  const skills = [...Object.keys(rules.skills), ...ABILITIES];

  const pick = (key: string, options: string[]) =>
    options.includes(choice[key]) ? choice[key] : (options[0] ?? "");
  // A described action in a fight must be answered before another is taken.
  const unanswered = snapshot.encounter.awaiting === character.id;
  const dying = character.status === "dying";
  // Whole-party rolls are for company, and in a fight only saving throws are shared.
  const canGroup =
    snapshot.characters.length > 1 && (enemies.length === 0 || choice.save === "yes");
  const group = canGroup && choice.group === "yes";
  const turnOf = activeTurnId(snapshot);
  const waitingFor = turnOf && turnOf !== character.id
    ? (snapshot.characters.find((c) => c.id === turnOf)?.name ?? "another combatant")
    : null;
  const conditions = character.conditions ?? [];
  // In a fight someone paralyzed can do nothing but wait for a better saving throw.
  const stuck = turnOf && !dying ? conditions.find((c) => INCAPACITATING.includes(c)) : undefined;
  const afflictions = snapshot.encounter.afflictions ?? [];
  // There is no grip to break in turning to stone.
  const onlyStone = afflictions.some((a) => a.target_id === character.id && a.harm === "stone")
    && !afflictions.some((a) => a.target_id === character.id && !a.harm
      && a.conditions.includes("restrained"));
  const held = conditions.includes("grappled") || (conditions.includes("restrained") && !onlyStone);
  const bleeding = snapshot.characters.filter((c) => c.status !== "dead"
    && afflictions.some((a) => a.harm === "wound" && a.target_id === c.id));
  const sleepers = snapshot.characters.filter((c) => c.id !== character.id
    && afflictions.some((a) => (a.spell === "sleep" || a.rouses) && a.target_id === c.id));
  const cutters = character.web_cutters ?? [];
  const webbed = cutters.length === 0 ? [] : snapshot.characters.filter((c) => c.status !== "dead"
    && afflictions.some((a) => a.clings && a.target_id === c.id));
  // Spells already cast that can strike once more this turn.
  const going = !turnOf ? [] : (snapshot.spells ?? []).filter((s) => s.caster_id === character.id
    && s.again && s.ready !== false && !(open && s.again !== "bonus") && !(s.again === "bonus" && snapshot.encounter.bonus_used));
  const beast = character.beast;
  const canChange = Boolean(turnOf && beast?.ready && !beast.changed);
  const cutter = cutters.find((c) => c.name === choice.cutter) ?? cutters[0];
  // "Hold back" exists only in combat, the others only while there is a reason for them.
  const possible = !(kind === "pass" && !turnOf) && !(kind === "escape" && !held)
    && !(kind === "cut" && !webbed.length) && !(kind === "again" && !going.length) && !(kind === "change" && !canChange)
    && !(kind === "ready" && !turnOf) && !(kind === "search" && !hiding) && !(kind === "wake" && !sleepers.length) && !(kind === "stanch" && !bleeding.length);
  const fastHands = open && talents.includes("fast_hands") && usables.some((i) => i.item_type === "potion");
  // What may follow the action, as the server reads it.
  const options = snapshot.encounter.bonus_options ?? [];
  const after: Kind[] = !open ? [] : [
    ...(spells.some((s) => options.includes(bonusSpell(s) ? rules.spells[s].name : "Quickened Spell"))
      ? ["cast" as const] : []),
    ...(going.length ? ["again" as const] : []),
    ...(fastHands && options.includes("Fast Hands") ? ["use_item" as const] : []),
  ];
  // Spells that do their harm at once can wait for a moment; so can one blow.
  const holdable = spells.filter((key) => {
    const s = rules.spells[key];
    return s && ["attack", "save", "auto"].includes(s.kind) && !s.bonus_action && !s.effect && !s.aim
      && (s.level === 0 || Object.entries(character.spell_slots)
        .some(([level, p]) => Number(level) >= s.level && p.max > p.used));
  });
  const active: Kind = open ? (after.includes(kind) ? kind : after[0] ?? "end")
    : dying ? "death_save" : stuck ? "pass" : possible ? kind : "free";

  const item = usables.find((i) => i.name === pick("potion", usables.map((u) => u.name)));
  // A wand or staff casts a spell of its own; the rest is as for any other casting.
  const scroll = active === "use_item" ? item?.scroll : undefined;
  const casts = scroll ? [{ spell: scroll, cost: 0, most: 0 }]
    : active === "use_item" ? item?.charges?.casts ?? [] : [];
  const itemCast = casts.find((c) => c.spell === choice.itemSpell) ?? casts[0];
  const casting = active === "cast" || Boolean(itemCast);
  const spell = itemCast ? itemCast.spell : pick("spell", spells);
  const known = rules.spells[spell];
  // Some spells offer several effects, and the effect decides who can be the target.
  const effects = casting ? known?.choices ?? [] : [];
  const effect = effects.find((e) => e.key === choice.effect) ?? effects[0];
  const spellInfo = effect
    ? { ...known, aim: effect.aim, effect: effect.effect,
      kind: effect.aim === "enemy" ? "hinder" : "boon" }
    : known;
  const slots = Object.entries(character.spell_slots)
    .filter(([level, p]) => spellInfo && Number(level) >= spellInfo.level && p.max > p.used)
    .map(([level]) => level);
  // An invocation alone does not teach the spell: no slot can be spent on it.
  const invoked = active === "cast" && atWill.includes(spell);
  if (invoked && !character.spells.includes(spell) && !character.feat_spells.includes(spell)) {
    slots.length = 0;
  }
  // Slot "0" asks for a casting at will, or for Magic Initiate's free one.
  if (spellInfo?.level && (invoked
    || (!character.feat_cast_used && character.feat_spells.includes(spell)))) {
    slots.unshift("0");
  }
  const onSelf = invoked && pick("slot", slots) === "0";
  const allyKind = ["heal", "stabilize", "revive"].includes(spellInfo?.kind ?? "")
    || spellInfo?.aim === "ally" || spellInfo?.aim === "other";
  const friendly = (active === "use_item" && !itemCast) || (casting && allyKind);
  const ongoing = active === "again"
    ? going.find((s) => s.spell === choice.again) ?? going[0] : undefined;
  // Dispel Magic ends what creatures have cast, on friend or foe.
  const enchanted = spellInfo?.aim !== "any" ? [] : [...snapshot.characters, ...foes].filter((t) =>
    (snapshot.spells ?? []).some((s) => s.caster && s.targets.includes(t.id)));
  // Without an enemy in sight, a spell to hinder one works in the story (a guard put to sleep).
  const inStory = spellInfo?.kind === "utility" || (spellInfo?.aim === "any" && !enchanted.length)
    || (spellInfo?.kind === "hinder" && enemies.length === 0 && !spellInfo.bonus_action);
  // Area spells, spells on oneself and story effects need no target.
  const untargeted = active === "use_item" && !itemCast ? Boolean(item?.charges)
    : spellInfo?.area || spellInfo?.aim === "self" || inStory || onSelf;
  // Spare the Dying needs someone dying, Revivify someone dead.
  const required = casting
    ? { stabilize: "dying", revive: "dead" }[spellInfo?.kind ?? ""]
    : undefined;
  const allies = snapshot.characters.filter((c) => (
    required ? c.status === required
      : !casting || !spellInfo?.aim
        || (c.status !== "dead" && (spellInfo.aim !== "other" || c.id !== character.id))
  ));
  const targetOptions: { id: string; name: string }[] = casting && spellInfo?.aim === "any"
    ? enchanted : friendly ? allies : foes;
  const targetIds = targetOptions.map((t) => t.id);
  const target = targetIds.includes(choice.target)
    ? choice.target
    : friendly && targetIds.includes(character.id) ? character.id : (targetIds[0] ?? "");

  // What a sorcerer can do to this spell, and pay for.
  const slotLevel = spellInfo?.level ? Number(pick("slot", slots)) || spellInfo.level : 0;
  // Casting a blade of fire, or calling guardian spirits, harms nobody yet.
  const harms = ["attack", "save", "auto"].includes(spellInfo?.kind ?? "")
    && spellInfo?.aim !== "self";
  const others = targetOptions.filter((t) => t.id !== target);
  const twists: [string, string][] = active !== "cast" ? [] : ([
    ["empowered", 1, harms],
    ["heightened", 3, (harms && spellInfo?.kind === "save") || (spellInfo?.kind === "hinder" && !inStory)],
    ["quickened", 2, Boolean(turnOf) && !spellInfo?.bonus_action && !spellInfo?.reaction],
    ["twinned", Math.max(1, slotLevel), !untargeted && !required && others.length > 0],
  ] as [string, number, boolean][])
    .filter(([key, cost, fits]) => fits && cost <= left("sorcery")
      && character.features?.metamagic?.includes(key))
    .map(([key, cost]) => [key, `${label(key)} (${cost} point${cost === 1 ? "" : "s"})`]);
  const twist = open && !spellInfo?.bonus_action && twists.some(([key]) => key === "quickened") ? "quickened"
    : twists.some(([key]) => key === choice.metamagic) ? choice.metamagic : "";
  const second = others.some((t) => t.id === choice.second) ? choice.second : others[0]?.id;
  // In a fight these leave the action free, and are done at once.
  const potionQuick = active === "use_item" && item?.item_type === "potion"
    && Boolean(turnOf) && talents.includes("fast_hands");
  const fastPotion = potionQuick && (open || choice.hands === "bonus");
  const quick = fastPotion || ongoing?.again === "bonus" || ((active === "cast" || Boolean(scroll))
    && Boolean(turnOf && (spellInfo?.bonus_action || twist === "quickened")));

  const fists = "Unarmed";
  const strikes = beast?.changed
    ? [fists, ...weapons.map((w) => w.name)] : [...weapons.map((w) => w.name), fists];
  // A paladin of level 2 or more may spend a slot on Divine Smite.
  const smiteSlots = character.class_name === "paladin" && character.level >= 2
    ? Object.entries(character.spell_slots).filter(([, p]) => p.max > p.used).map(([l]) => l)
    : [];
  const aimed = weapons.find((w) => w.name === pick("weapon", strikes));
  const melee = aimed?.properties.ability !== "dex";
  const canReckless = talents.includes("reckless") && melee;
  const canStun = talents.includes("stunning_strike") && melee && left("ki") > 0;
  const smite = smiteSlots.includes(choice.smite) ? Number(choice.smite) : 0;

  // Charges of a magic weapon, spent on the first hit.
  const weaponCharges = aimed?.charges;
  const arrows = /^(long|short)bow$/.test(String(aimed?.properties?.weapon ?? ""))
    ? character.items.filter((i) => /^Arrow of Slaying \(/.test(i.name)).map((i) => i.name) : [];
  const arrow = arrows.includes(choice.arrow) ? choice.arrow : "";
  const onHit = Math.min(weaponCharges?.on_hit ?? 0, weaponCharges?.left ?? 0);
  const chargesFor = (from: number, to: number): string[] =>
    Array.from({ length: Math.max(0, to - from + 1) }, (_, i) => String(from + i));
  const hitCharges = Math.min(Number(choice.hitCharges ?? 0), onHit);
  const castCharges = itemCast && item?.charges
    ? chargesFor(itemCast.cost, Math.min(itemCast.most, item.charges.left)) : [];

  const heldNow = pick("held", [...strikes, ...holdable.map((s) => `spell:${s}`)]);
  const heldSpell = heldNow.startsWith("spell:") ? heldNow.slice(6) : "";
  const heldSlots = heldSpell && rules.spells[heldSpell].level > 0
    ? Object.entries(character.spell_slots)
      .filter(([level, p]) => Number(level) >= rules.spells[heldSpell].level && p.max > p.used)
      .map(([level]) => level) : [];
  const trigger = pick("trigger", TRIGGERS.map(([key]) => key)) as NonNullable<Intent["trigger"]>;

  const buildIntent = (): Intent => {
    // Advantage and disadvantage are decided by the server.
    switch (active) {
      case "check": {
        const save = choice.save === "yes";
        const options = save ? ABILITIES : skills;
        return { type: "check", skill: pick("skill", options), save, ...(group && { group }) };
      }
      case "search":
        return { type: "check", skill: "perception", save: false };
      case "attack":
        return {
          type: "attack", target_id: target, item: pick("weapon", strikes),
          ...(smite > 0 && { smite }), ...(hitCharges > 0 && { charges: hitCharges }),
          ...(arrow && { arrow }),
          ...(canReckless && choice.reckless === "yes" && { reckless: true }),
          ...(canStun && choice.stunning === "yes" && { stunning: true }),
        };
      case "cast":
        return {
          type: "cast", spell,
          slot_level: spellInfo?.level ? Number(pick("slot", slots)) : 0,
          target_id: untargeted ? undefined : target,
          ...(effect && { choice: effect.key }),
          ...(twist && twist !== "quickened" && { metamagic: twist }),
          ...(twist === "twinned" && { second_target_id: second }),
        };
      case "use_item":
        return {
          type: "use_item", item: item?.name, target_id: untargeted ? undefined : target,
          ...(itemCast && !scroll && { spell, charges: Number(pick("charges", castCharges)) }),
          ...(effect && { choice: effect.key }),
        };
      case "again":
        return {
          type: "again", spell: ongoing?.spell, target_id: ongoing?.bound ? undefined : target,
        };
      case "wake":
        return { type: "wake", target_id: pick("sleeper", sleepers.map((c) => c.id)) };
      case "stanch":
        return { type: "stanch", target_id: pick("bleeding", bleeding.map((c) => c.id)) };
      case "change":
        return { type: "change" };
      case "ready":
        return {
          type: "ready", trigger,
          ...(trigger === "attacks" && {
            second_target_id: pick("ward", [character.id, ...snapshot.characters.map((c) => c.id)]),
          }),
          ...(heldSpell
            ? { spell: heldSpell, slot_level: Number(pick("heldSlot", heldSlots)) || 0 }
            : { item: heldNow }),
        };
      case "cut":
        return {
          type: "cut", target_id: pick("webbed", webbed.map((c) => c.id)),
          ...(cutter?.spell ? { spell: cutter.spell } : { item: cutter?.item }),
        };
      default:
        return { type: active };
    }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    await act(buildIntent());
  };

  const act = async (intent: Intent) => {
    if (quick && intent.type !== "end") {
      await send(() => api("/character/spells/quick", {
        token: seat.token,
        body: {
          ...(!fastPotion && { spell: ongoing?.spell ?? spell }),
          ...(ongoing && { again: true }),
          slot_level: intent.slot_level ?? 0, target_id: intent.target_id ?? "",
          ...((scroll || fastPotion) && { item: item?.name }),
          ...(twist === "quickened" && { quickened: true }),
          ...(effect && { choice: effect.key }),
        },
      }));
      return;
    }
    const actionText = (!open && text.trim()) || (active === "free" ? "" : active === "search" ? SEARCHING : defaultText(
      intent, active === "wake" ? sleepers : active === "stanch" ? bleeding
        : active === "cut" ? webbed : targetOptions, effect?.label,
    ));
    if (!actionText) return;
    const payload = JSON.stringify([actionText, intent]);
    if (attempt.current?.payload !== payload) {
      attempt.current = { payload, id: newActionId() };
    }
    const clientActionId = attempt.current.id;
    await send(async () => {
      await api("/action/submit_turn", {
        token: seat.token,
        body: {
          session_id: seat.sessionId,
          character_id: character.id,
          client_action_id: clientActionId,
          action_text: actionText,
          intent,
        },
      });
      attempt.current = null;
      setText("");
    });
  };

  const send = async (request: () => Promise<unknown>) => {
    setSending(true);
    setError(null);
    try {
      await request();
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : "The action failed");
    } finally {
      setSending(false);
    }
  };

  const select = (key: string, name: string, options: [string, string][], value?: string) => (
    <Select bare name={name} options={options}
      value={value ?? pick(key, options.map(([v]) => v))}
      onChange={(next) => setChoice({ ...choice, [key]: next })} />
  );
  const effectSelect = effects.length > 0
    && select("effect", "Effect", effects.map((e) => [e.key, e.label]), effect?.key);
  const targetSelect = select("target", "Target", targetOptions.map((t) => [t.id, t.name]), target);

  const cannotAct = character.status === "dead" || character.status === "stable";
  const needsTarget = active === "attack" || (ongoing && !ongoing.bound) || (casting && !untargeted);
  // Why the button is off, in words, for the cases a player cannot see for themselves.
  const missing =
    (hiding && foes.length === 0 && !inStory && !friendly
      && (needsTarget || (casting && spellInfo?.area) || (casting && spellInfo?.aim === "enemy"))
      && "Nobody is in sight. Choose “Search for hidden creatures”.")
    || (needsTarget && !target && (active === "attack" || ongoing ? "No enemy to attack." : "No valid target."))
    || (active === "cast" && spellInfo?.level > 0 && slots.length === 0
      && "No spell slot left for this spell.")
    || (itemCast && !scroll && castCharges.length === 0 && "Too few charges are left for this spell.")
    || (casting && spellInfo?.area && !inStory && spellInfo.aim !== "self"
      && spellInfo.kind !== "heal" && spellInfo.kind !== "boon"
      && foes.length === 0
      && "There are no enemies to hit.")
    || (active === "use_item" && !item && "You have nothing to use: no potion, no scroll, no charged magic.")
    || "";
  const blockedReason = cannotAct
    ? `${character.name} cannot act (${character.status}).`
    : offline ? "Reconnecting to the server…"
      : waitingFor ? `Waiting for ${waitingFor}’s turn.`
        : unanswered ? "Waiting for the Dungeon Master to answer."
          : missing;

  return (
    <form ref={form} className="panel action-bar" onSubmit={submit} aria-label="Your action">
      {turnOf === character.id && !dying && (
        <TurnMarks snapshot={snapshot} character={character} />
      )}
      {open && (
        <div className="open-turn">
          <strong>
            A bonus action is left.{!snapshot.session.dm_player_id && " The story follows when your turn ends."}
          </strong>
          <BonusAbilities seat={seat} snapshot={snapshot} character={character} foes={foes}
            disabled={sending || offline} send={send} />
        </div>
      )}
      {active !== "end" && <div className="row">
        {open ? (
          <select aria-label="Bonus action" value={active} onChange={(e) => setKind(e.target.value as Kind)}>
            {after.map((k) => (
              <option key={k} value={k}>
                {k === "cast" ? "Cast a spell" : k === "again" ? "Strike again with a spell" : "Use a potion"}
              </option>
            ))}
          </select>
        ) : dying ? (
          <strong>You are dying: make a death saving throw.</strong>
        ) : stuck ? (
          <strong>You are {label(stuck).toLowerCase()}: you can only hold back this turn.</strong>
        ) : (
          <select aria-label="Action type" value={active} onChange={(e) => setKind(e.target.value as Kind)}>
            {KINDS.filter(([k]) => k !== "cast" || spells.length > 0).map(([k, name]) => (
              <option key={k} value={k}>{name}</option>
            ))}
            {hiding && <option value="search">Search for hidden creatures</option>}
            {going.length > 0 && <option value="again">Strike again with a spell</option>}
            {canChange && <option value="change">Change shape</option>}
            {held && <option value="escape">Break free</option>}
            {webbed.length > 0 && <option value="cut">Cut the web</option>}
            {sleepers.length > 0 && <option value="wake">Shake an ally</option>}
            {bleeding.length > 0 && <option value="stanch">Stanch the wound</option>}
            {turnOf && enemies.length > 0 && <option value="ready">Ready an action</option>}
            {turnOf && <option value="pass">Hold back</option>}
          </select>
        )}
        {ongoing && (
          <>
            {select("again", "Which spell", going.map((s) => [s.spell, s.name]), ongoing.spell)}
            {!ongoing.bound && targetSelect}
            <small>{ongoing.about}</small>
          </>
        )}
        {active === "wake" && select("sleeper", "Whom to shake", sleepers.map((c) => [c.id, c.name]))}
        {active === "change" && (
          <small>
            You become half {beast!.kind.replace("were", "")}: natural weapons, and half damage from
            weapons without magic, until the fight ends. If the Wisdom save fails, the beast takes
            your next turn and strikes at anybody, friends too.
          </small>
        )}
        {active === "ready" && (
          <>
            {select("trigger", "What to wait for", TRIGGERS)}
            {trigger === "attacks" && snapshot.characters.length > 1 && select("ward", "Whom to guard", [
              [character.id, "Myself"],
              ...snapshot.characters.filter((c) => c.id !== character.id && c.status !== "dead")
                .map((c): [string, string] => [c.id, c.name]),
            ])}
            {select("held", "What to do then", [
              ...strikes.map((w): [string, string] => [w, `Strike with ${w}`]),
              ...holdable.map((s): [string, string] => [`spell:${s}`, `Cast ${rules.spells[s].name}`]),
            ])}
            {heldSlots.length > 0 && select("heldSlot", "Slot of the held spell",
              heldSlots.map((l): [string, string] => [l, `Level ${l} slot`]))}
            <small>
              It happens once, before your next turn, and takes your reaction.
              {heldSpell && rules.spells[heldSpell].level > 0
                && " The slot is spent now, and you concentrate on the spell until then."}
            </small>
          </>
        )}
        {active === "stanch" && select("bleeding", "Whose wound", bleeding.map((c) => [c.id, c.name]))}
        {active === "cut" && (
          <>
            {select("webbed", "Whose web", webbed.map((c) => [c.id, c.id === character.id ? "Myself" : c.name]))}
            {select("cutter", "With what", cutters.map((c) => [c.name, c.name]))}
          </>
        )}
        {active === "check" && (
          <>
            {select("save", "Roll type", [["no", "Check"], ["yes", "Saving throw"]])}
            {select("skill", "Skill", (choice.save === "yes" ? ABILITIES : skills).map((s) => [s, label(s)]))}
            {canGroup && select("group", "Who rolls", [["no", "Only me"], ["yes", "Whole party"]])}
            {choice.skill === "stealth" && choice.save !== "yes" && enemies.length === 0 && (
              <small>Creatures you meet next are surprised if they do not notice you.</small>
            )}
          </>
        )}
        {active === "attack" && (
          <>
            {select("weapon", "Weapon", strikes.map((w) =>
              [w, w === fists && beast?.changed ? `Shape of the ${beast.kind}` : w]))}
            {targetSelect}
            {smiteSlots.length > 0 && select("smite", "Divine Smite", [
              ["0", "No smite"],
              ...smiteSlots.map((l): [string, string] => [l, `Smite (level ${l} slot)`]),
            ])}
            {arrows.length > 0 && select("arrow", "Arrow", [
              ["", "Ordinary arrow"], ...arrows.map((a): [string, string] => [a, a]),
            ], arrow)}
            {canReckless && select("reckless", "Reckless Attack", [
              ["no", "Not reckless"], ["yes", "Reckless (advantage for both sides)"],
            ])}
            {canStun && select("stunning", "Stunning Strike", [
              ["no", "No stunning strike"], ["yes", "Stunning strike (1 ki)"],
            ])}
            {onHit > 0 && select("hitCharges", "Charges", [
              ["0", "No charge"],
              ...chargesFor(1, onHit).map((n): [string, string] => [n, `${charges(n)} on a hit`]),
            ], String(hitCharges))}
          </>
        )}
        {active === "cast" && (
          <>
            {select("spell", "Spell", spells.map((s) => [s, rules.spells[s]?.name ?? s]))}
            {spellInfo?.level > 0 && select("slot", "Spell slot", slots.map((s) => [s, s === "0" ? (invoked ? "At will" : "Free (feat)") : `Level ${s} slot`]))}
            {effectSelect}
            {!untargeted ? targetSelect : (
              <span>
                {inStory ? "Story effect"
                  : spellInfo.aim === "self" || onSelf ? "On yourself"
                    : spellInfo.aim === "enemy" ? "Against all enemies"
                      : spellInfo.aim === "ally" ? "On the whole party"
                      : spellInfo.kind === "heal" ? "Heals the party" : "Hits all enemies"}
              </span>
            )}
            {twists.length > 0
              && select("metamagic", "Metamagic", [["", "No metamagic"], ...twists], twist)}
            {twist === "twinned"
              && select("second", "Second target", others.map((t) => [t.id, t.name]), second)}
            {spellInfo?.effect && !inStory && <small>{spellInfo.effect}</small>}
          </>
        )}
        {active === "use_item" && (
          <>
            {select("potion", "Item", usables.map((p) => [p.name, p.name]))}
            {casts.length > 1 && select("itemSpell", "Spell of the item",
              casts.map((c) => [c.spell, rules.spells[c.spell]?.name ?? label(c.spell)]), spell)}
            {itemCast && castCharges.length > 0 && select("charges", "Charges",
              castCharges.map((n) => [n, charges(n)]))}
            {effectSelect}
            {!untargeted ? targetSelect : (
              <span>{!itemCast || inStory ? "Story effect" : spellInfo?.aim === "self" ? "On yourself"
                : allyKind ? "On the party" : "Against all enemies"}</span>
            )}
            {potionQuick && !open && select("hands", "Fast Hands", [
              ["action", "As your action"], ["bonus", "As a bonus action"],
            ])}
            {!itemCast && item?.works && <small>{item.works}</small>}
            {effect && !inStory && <small>{effect.effect}</small>}
          </>
        )}
      </div>}
      {!open && <textarea
        aria-label="Action description"
        placeholder={active === "free" ? "What do you do?" : "Add flavour (optional)"}
        maxLength={1000}
        rows={2}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            if (!sending) e.currentTarget.form?.requestSubmit();
          }
        }}
      />}
      {error && <p className="error" role="alert">{error}</p>}
      {charms.length > 0 && !dying && (
        <p className="notice">
          Charmed by {[...new Set(charms.map((a) => a.source))].join(" and ")}: you will not harm{" "}
          {charms.length > 1 ? "them" : "it"}. Every turn ends with a new saving throw.
        </p>
      )}
      {blockedReason && <p className="notice" role="status">{blockedReason}</p>}
      {open && (
        <button type="button" className={active === "end" ? undefined : "quiet"}
          disabled={sending || offline} onClick={() => act({ type: "end" })}>
          End turn
        </button>
      )}
      {active !== "end" && <button disabled={sending || Boolean(blockedReason) || (active === "free" && !text.trim())}>
        {sending ? (dmBusy ? "Resolving…" : "Sending…")
          : fastPotion ? "Use (bonus action)" : ongoing && quick ? "Strike (bonus action)" : quick ? "Cast (bonus action)" : "Take action"}
      </button>}
    </form>
  );
}

const charges = (n: string) => `${n} charge${n === "1" ? "" : "s"}`;

const TRIGGERS: [string, string][] = [
  ["attacks", "A creature attacks"], ["casts", "A creature casts a spell"],
  ["appears", "A creature comes out of hiding"],
];

const SEARCHING = "I search for whoever is hiding.";

function defaultText(
  intent: Intent, targets: { id: string; name: string }[], effect?: string,
): string {
  const target = targets.find((t) => t.id === intent.target_id)?.name;
  switch (intent.type) {
    case "check":
      return `${intent.group ? "We" : "I"} attempt a ${label(intent.skill ?? "")} ${intent.save ? "saving throw" : "check"}.`;
    case "attack":
      return `I attack ${target} with my ${intent.item ?? "fists"}.`;
    case "cast":
      return `I cast ${label(intent.spell ?? "")}${effect ? `, ${effect},` : ""}${target ? ` at ${target}` : ""}.`;
    case "use_item":
      return `I use ${intent.item}${target ? ` on ${target}` : ""}.`;
    case "pass":
      return "I hold back and watch.";
    case "wake":
      return `I shake ${target} to bring them to their senses.`;
    case "stanch":
      return `I press down on the wound of ${target}.`;
    case "ready":
      return `I hold back, ready to ${intent.spell ? `cast ${label(intent.spell)}` : `strike with my ${intent.item}`}.`;
    case "end":
      return "I end my turn.";
    case "change":
      return "I let the beast in me out.";
    case "cut":
      return `I cut at the web around ${target}.`;
    case "again":
      return `I strike again with ${label(intent.spell ?? "")}${target ? ` at ${target}` : ""}.`;
    case "escape":
      return "I struggle to break free.";
    default:
      return "I cling to life.";
  }
}
