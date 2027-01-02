import { useState, type FormEvent, type ReactElement } from "react";
import {
  ABILITIES, api, awaitsAnswer, label, useRequest, type Rules, type Snapshot, type Turn,
} from "../api";
import { CharacterSheet } from "./CharacterSheet";
import { MonsterPicker } from "./MonsterPicker";
import { Select } from "./Select";
import { Sight } from "./Sight";

type Field =
  | "character" | "enemy" | "creature" | "ally" | "name" | "count" | "skill" | "dc" | "save"
  | "advantage" | "dice" | "reason" | "item" | "owned" | "quantity" | "type" | "amount"
  | "condition" | "active" | "ambush";

/** What the Dungeon Master can do, and what each needs. */
const ACTIONS: Record<string, { title: string; fields: Field[] }> = {
  spawn_enemy: { title: "Add monsters", fields: ["creature", "count", "name", "ambush"] },
  ability_check: { title: "Ask one character to roll", fields: ["character", "save", "skill", "dc", "advantage"] },
  party_check: { title: "Ask the whole party to roll", fields: ["save", "skill", "dc", "advantage"] },
  damage_character: { title: "Harm a character", fields: ["character", "dice", "reason"] },
  heal_character: { title: "Heal a character", fields: ["character", "dice"] },
  cure: { title: "Cure lasting harm", fields: ["character"] },
  award_inspiration: { title: "Give inspiration", fields: ["character"] },
  damage_enemy: { title: "Harm a monster", fields: ["enemy", "dice"] },
  grant_item: { title: "Give an item", fields: ["character", "item", "quantity", "type"] },
  remove_item: { title: "Take an item", fields: ["character", "owned", "quantity"] },
  change_gold: { title: "Give or take gold", fields: ["character", "amount", "reason"] },
  set_condition: { title: "Set a condition", fields: ["character", "condition", "active"] },
  add_companion: { title: "Add a companion", fields: ["character", "ally", "name"] },
};

/** The table of a human Dungeon Master. */
export function DmPanel({ snapshot, rules, token, onLookUp }: {
  snapshot: Snapshot;
  rules: Rules;
  token: string;
  onLookUp?: (monster: string) => void;
}) {
  const { busy, error, run } = useRequest();
  const [values, setValues] = useState<Record<string, string>>({});
  const [action, setAction] = useState("spawn_enemy");
  const [story, setStory] = useState("");
  const [replyTo, setReplyTo] = useState<string | null>(null);
  const [finish, setFinish] = useState(true);
  // Sheets are drawn only while their section is open.
  const [sheetsOpen, setSheetsOpen] = useState(false);
  const base = `/session/${snapshot.session.id}/dm`;
  const { characters, encounter, turns } = snapshot;

  const unanswered = turns.filter(awaitsAnswer);
  // The oldest waiting action comes first unless the DM chose otherwise.
  const target: Turn | undefined = replyTo === ""
    ? undefined
    : (unanswered.find((t) => t.id === replyTo) ?? unanswered[0]);
  const nameOf = (id: string | null) => characters.find((c) => c.id === id)?.name ?? "Someone";
  const living = encounter.enemies.filter((e) => e.hp > 0);
  const active = encounter.order?.[encounter.current ?? -1]?.id;
  const monster = living.find((e) => e.id === active);
  const victims = [
    ...characters.filter((c) => c.hp > 0),
    ...(snapshot.companions ?? []),
  ];
  const endsTurn = Boolean(target && encounter.awaiting === target.character_id);
  const conditions = (rules.conditions ?? []).filter((c) => c !== "unconscious");

  const pick = (key: string, options: string[]) =>
    options.includes(values[key]) ? values[key] : (options[0] ?? "");
  const set = (key: string, value: string) => setValues((v) => ({ ...v, [key]: value }));

  const select = (key: string, name: string, options: [string, string][]) => (
    <Select key={key} name={name} options={options} value={pick(key, options.map(([v]) => v))}
      onChange={(next) => set(key, next)} />
  );
  const input = (key: string, name: string, initial = "", props = {}) => (
    <label key={key}>
      {name}
      <input value={values[key] ?? initial} onChange={(e) => set(key, e.target.value)} {...props} />
    </label>
  );

  const character = characters.find(
    (c) => c.id === pick("character", characters.map((x) => x.id)),
  );
  const save = pick("save", ["no", "yes"]) === "yes";
  const slotsLeft = (e: (typeof living)[number]) => {
    const slots = Object.entries(rules.monster_stats?.[e.monster]?.slots ?? {});
    if (!slots.length) return "";
    return `, spell slots left: ${slots.map(([level, count]) =>
      `${count - (e.slots_used?.[level] ?? 0)} of level ${level}`).join(", ")}`;
  };
  const skills: string[] = save ? [...ABILITIES] : [...Object.keys(rules.skills), ...ABILITIES];

  const render: Record<Field, () => ReactElement> = {
    character: () => select("character", "Character", characters.map((c) => [c.id, c.name])),
    enemy: () => select("enemy", "Monster", living.map((e) => [e.id, e.name])),
    creature: () => (
      <MonsterPicker key="creature" monsters={rules.monsters ?? {}} stats={rules.monster_stats}
        value={values.creature ?? "goblin"} onChange={(key) => set("creature", key)} />
    ),
    ally: () => select("ally", "Creature", (rules.allies ?? []).map((a) => [a.key, a.name])),
    name: () => input("name", "Name (optional)", "", { maxLength: 40 }),
    count: () => input("count", "How many", "1", { type: "number", min: 1, max: 8 }),
    skill: () => select("skill", "Skill", skills.map((s) => [s, label(s)])),
    dc: () => input("dc", "Difficulty (DC)", "12", { type: "number", min: 1, max: 30 }),
    save: () => select("save", "Roll type", [["no", "Check"], ["yes", "Saving throw"]]),
    advantage: () => select("advantage", "Advantage",
      [["none", "Neither"], ["advantage", "Advantage"], ["disadvantage", "Disadvantage"]]),
    dice: () => input("dice", "Dice", "1d6", { maxLength: 30 }),
    reason: () => input("reason", "Reason", "", { maxLength: 80 }),
    item: () => input("item", "Item", "", { maxLength: 60 }),
    owned: () => select("owned", "Item", (character?.items ?? []).map((i) => [i.name, i.name])),
    quantity: () => input("quantity", "Quantity", "1", { type: "number", min: 1 }),
    type: () => select("type", "Kind",
      [["gear", "Gear"], ["weapon", "Weapon"], ["armor", "Armor"], ["potion", "Potion"]]),
    amount: () => input("amount", "Gold (negative takes)", "10", { type: "number" }),
    condition: () => select("condition", "Condition", conditions.map((c) => [c, label(c)])),
    ambush: () => (
      <label key="ambush" title="Their Stealth against everyone's passive Perception. Only for a new fight.">
        <input type="checkbox" checked={values.ambush === "yes"}
          onChange={(e) => set("ambush", e.target.checked ? "yes" : "no")} />{" "}
        Lying in wait
      </label>
    ),
    active: () => select("active", "Change", [["yes", "Apply"], ["no", "Remove"]]),
  };

  /** The request arguments for the chosen action. */
  const args = (): Record<string, string | number | boolean> => {
    const written = (key: string, fallback = "") => values[key] ?? fallback;
    const number = (key: string, fallback: number) => Number(values[key] ?? fallback);
    const character_id = character?.id ?? "";
    const check = {
      name: pick("skill", skills), dc: number("dc", 12), save,
      advantage: pick("advantage", ["none", "advantage", "disadvantage"]),
    };
    switch (action) {
      case "spawn_enemy":
        return {
          monster: written("creature", "goblin"), count: number("count", 1),
          name: written("name"), ...(values.ambush === "yes" && { ambush: true }),
        };
      case "ability_check":
        return { character_id, ...check };
      case "party_check":
        return check;
      case "damage_character":
        return { character_id, dice: written("dice", "1d6"), reason: written("reason") || "Hazard" };
      case "heal_character":
        return { character_id, dice: written("dice", "1d6") };
      case "cure":
      case "award_inspiration":
        return { character_id };
      case "damage_enemy":
        return { enemy_id: pick("enemy", living.map((e) => e.id)), dice: written("dice", "1d6") };
      case "grant_item":
        return {
          character_id, name: written("item"), quantity: number("quantity", 1),
          item_type: pick("type", ["gear", "weapon", "armor", "potion"]),
        };
      case "remove_item":
        return {
          character_id, quantity: number("quantity", 1),
          item_name: pick("owned", (character?.items ?? []).map((i) => i.name)),
        };
      case "change_gold":
        return {
          character_id, amount_gp: number("amount", 10),
          reason: written("reason") || "The story",
        };
      case "set_condition":
        return {
          character_id, condition: pick("condition", conditions),
          active: pick("active", ["yes", "no"]) === "yes",
        };
      default:
        return {
          character_id, name: written("name"),
          creature: pick("ally", (rules.allies ?? []).map((a) => a.key)),
        };
    }
  };

  const narrate = (event: FormEvent) => {
    event.preventDefault();
    if (!story.trim() || busy) return;
    run(async () => {
      await api(`${base}/narrate`, {
        token,
        body: { text: story.trim(), turn_id: target?.id ?? null, end_turn: endsTurn && finish },
      });
      setStory("");
      setReplyTo(null);
    });
  };

  /** Take or give back a fixed number of hit points, straight from the monster's row. */
  const adjust = (enemyId: string, tool: "damage_enemy" | "heal_enemy") => {
    const amount = Math.max(1, Math.min(999, Math.round(Number(values[`hp:${enemyId}`] ?? 5)) || 1));
    run(() => api(`${base}/act`, {
      token,
      body: {
        tool,
        args: tool === "damage_enemy" ? { enemy_id: enemyId, dice: String(amount) } : { enemy_id: enemyId, amount },
      },
    }));
  };

  const play = (kind: "attack" | "auto" | "hold") => run(() => api(`${base}/monster`, {
    token,
    body: {
      enemy_id: monster!.id, action: kind,
      target_id: kind === "attack" ? pick("victim", victims.map((v) => v.id)) : "",
    },
  }));

  return (
    <section className="panel dm" aria-label="Dungeon Master">
      <h2>Dungeon Master</h2>

      {living.length > 0 && (
        <ul className="dm-enemies" aria-label="Monsters">
          {living.map((e) => (
            <li key={e.id}>
              {e.name}: {e.hp}/{e.max_hp} HP, AC {e.armor_class}{slotsLeft(e)}
              {e.shoots && ", shoots from afar"}<Sight enemy={e} />{" "}
              <span className="hp-edit">
                <input type="number" min={1} max={999} aria-label={`Hit points to change for ${e.name}`}
                  value={values[`hp:${e.id}`] ?? "5"} onChange={(ev) => set(`hp:${e.id}`, ev.target.value)} />
                <button type="button" className="quiet" disabled={busy} aria-label={`Harm ${e.name}`}
                  onClick={() => adjust(e.id, "damage_enemy")}>&minus;</button>
                <button type="button" className="quiet" disabled={busy} aria-label={`Heal ${e.name}`}
                  onClick={() => adjust(e.id, "heal_enemy")}>+</button>
              </span>{" "}
              {onLookUp && (
                <button className="quiet" aria-label={`Stat block of ${e.name}`}
                  onClick={() => onLookUp(e.monster)}>
                  Stat block
                </button>
              )}
            </li>
          ))}
        </ul>
      )}

      {characters.length > 0 && (
        <details className="dm-sheets" onToggle={(e) => setSheetsOpen(e.currentTarget.open)}>
          <summary>Character sheets</summary>
          {sheetsOpen && (() => {
            const shown = characters.find(
              (c) => c.id === pick("sheet", characters.map((x) => x.id)),
            );
            return (
              <>
                {select("sheet", "Sheet of", characters.map((c) => [c.id, c.name]))}
                {/* No drop, ability or shortcut handlers: the DM can read, not change. */}
                {shown && <CharacterSheet character={shown} rules={rules}
                  afflictions={encounter.afflictions} />}
              </>
            );
          })()}
        </details>
      )}

      {monster && encounter.manual && (
        <div className="dm-monster">
          <strong>{monster.name}&rsquo;s turn</strong>
          {select("victim", "Target", victims.map((v) => [v.id, `${v.name} (${v.hp} HP)`]))}
          <div className="row">
            <button disabled={busy || !victims.length} onClick={() => play("attack")}>Attack</button>
            <button className="quiet" disabled={busy} onClick={() => play("auto")}>Auto attack</button>
            <button className="quiet" disabled={busy} onClick={() => play("hold")}>Hold back</button>
          </div>
        </div>
      )}
      <label className="check">
        <input
          type="checkbox" checked={!encounter.manual} disabled={busy}
          onChange={(e) => run(() => api(base, {
            token,
            body: {
              player_id: snapshot.session.dm_player_id, auto_monsters: e.target.checked,
            },
          }))}
        />
        Monsters attack automatically
      </label>

      <form onSubmit={narrate}>
        <label>
          Replying to
          <select aria-label="Replying to" value={target?.id ?? ""}
            onChange={(e) => setReplyTo(e.target.value)}>
            {unanswered.map((t) => (
              <option key={t.id} value={t.id}>
                {nameOf(t.character_id)}: {t.action_text.slice(0, 40)}
              </option>
            ))}
            <option value="">Nothing: new narration</option>
          </select>
        </label>
        <textarea
          aria-label="Narration" rows={4} maxLength={4000} value={story}
          placeholder="What happens?" onChange={(e) => setStory(e.target.value)}
        />
        {endsTurn && (
          <label className="check">
            <input type="checkbox" checked={finish} onChange={(e) => setFinish(e.target.checked)} />
            Finish {nameOf(target!.character_id)}&rsquo;s turn
          </label>
        )}
        <button disabled={busy || !story.trim()}>Send to the party</button>
      </form>
      {unanswered.length > 0 && <small>{unanswered.length} waiting for your reply.</small>}

      <details open>
        <summary>Toolbox</summary>
        <label>
          Action
          <select aria-label="Action" value={action} onChange={(e) => setAction(e.target.value)}>
            {Object.entries(ACTIONS).map(([key, a]) => (
              <option key={key} value={key}>{a.title}</option>
            ))}
          </select>
        </label>
        {ACTIONS[action].fields.map((field) => render[field]())}
        <button
          disabled={busy || characters.length === 0 || (action === "damage_enemy" && !living.length)}
          onClick={() => run(() => api(`${base}/act`, {
            token, body: { tool: action, args: args() },
          }))}
        >
          Do it
        </button>
      </details>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
