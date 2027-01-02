import { useState, type KeyboardEvent, type ReactNode } from "react";
import {
  ABILITIES, harmNotes, label, signed, spellHint, wayOut,
  type AbilityUse, type ActiveSpell, type Affliction, type Character, type ClassAbility, type Item, type Note,
  type Rules,
} from "../api";
import type { Shortcut } from "./Adventure";
import { About } from "./About";
import { Bag } from "./Bag";
import { useConfirm } from "./Confirm";

/** Rulebook passages, each folded away under its name. */
export function Passages({ title, notes }: { title: string; notes: Note[] }) {
  if (!notes.length) return null;
  return (
    <details>
      <summary>{title}</summary>
      {notes.map((note, i) => (
        <details key={i} className="about">
          <summary>{note.name}</summary>
          <p>{note.text}</p>
        </details>
      ))}
      <small>Rulebook text. The game plays out only the traits and features it lists.</small>
    </details>
  );
}

/** Filled and spent uses, drawn as gems. */
function Pips({ name, left, max }: { name: string; left: number; max: number }) {
  return (
    <span className="pips" role="img" aria-label={`${name}: ${left} of ${max} left`}>
      {Array.from({ length: max }, (_, i) => (
        <i key={i} className={i < left ? "pip full" : "pip"} />
      ))}
    </span>
  );
}

function Stat({ name, value, hint }: { name: string; value: ReactNode; hint?: string }) {
  return (
    <div className="stat" title={hint}>
      <strong>{value}</strong>
      <span>{name}</span>
    </div>
  );
}

/** Spell slots and class resources: everything that runs out. */
function Resources({ character: c }: { character: Character }) {
  const slots = Object.entries(c.spell_slots);
  const resources = c.resources ?? [];
  if (!slots.length && !resources.length) return null;
  return (
    <div className="resources" aria-label="Resources" role="group">
      {resources.map((r) => (
        <div key={r.key} className="resource" title={`Returns on a ${r.recharge} rest`}>
          <span>{r.name}</span>
          {r.points || r.max > 6 ? (
            <span className="pool">
              <meter min={0} max={r.max} value={r.left} aria-label={`${r.name} left`} />
              <strong>{r.left}/{r.max}</strong>
            </span>
          ) : (
            <Pips name={r.name} left={r.left} max={r.max} />
          )}
          <small>{r.recharge} rest</small>
        </div>
      ))}
      {slots.map(([level, p]) => (
        <div key={level} className="resource slot"
          title={c.class_name === "warlock" ? "Returns on any rest" : "Returns on a long rest"}>
          <span>Level {level} slots</span>
          <Pips name={`Level ${level} spell slots`} left={p.max - p.used} max={p.max} />
          <small>{c.class_name === "warlock" ? "short" : "long"} rest</small>
        </div>
      ))}
    </div>
  );
}

export interface Play {
  characters: Character[];
  enemies: { id: string; name: string; out_of_sight?: boolean }[];
  disabled: boolean;
  onUse: (use: AbilityUse) => void;
}

/** One class ability, with whatever must be chosen before using it. */
/** Effects that other lines of the sheet tell: Aid's by its spell, the last three by their harm. */
const TOLD_ELSEWHERE = ["aided", "located", "drained", "weakened", "unhealing"];
/** Effects that are bad news, and those with a number worth showing. */
const BAD_EFFECTS = ["berserk", "exhausted", "reckless"];
const effectText = (key: string, value: string) => label(key) + (
  key === "inspired" ? ` (${value})` : key === "exhausted" ? ` (level ${value})`
    : key === "sacred" ? ` weapon (+${value} to hit)` : "");

function AbilityCard({ ability: a, character: c, play }: {
  ability: ClassAbility;
  character: Character;
  play?: Play;
}) {
  const [target, setTarget] = useState("");
  const [slot, setSlot] = useState("1");
  const [amount, setAmount] = useState("1");
  const [cure, setCure] = useState(false);
  const cures = a.key === "lay_on_hands";
  const pool = (c.resources ?? []).find((r) => r.key === a.resource);
  const targets: { id: string; name: string }[] = !play ? []
    : a.target === "enemy" ? play.enemies.filter((e) => !e.out_of_sight)
      : play.characters.filter((x) => a.key !== "inspire" || x.id !== c.id);
  const chosen = targets.some((t) => t.id === target) ? target : (targets[0]?.id ?? "");
  const empty = Boolean(a.resource) && a.key !== "convert_slot" && !pool?.left;
  const blocked = !play || play.disabled || empty
    || (a.fight_only && play.enemies.length === 0)
    || (Boolean(a.target) && !chosen) || (cures && cure && (pool?.left ?? 0) < 5);

  return (
    <li className="ability-card">
      <div className="ability-head">
        <strong>{a.name}</strong>
        <span className={`tag ${a.action}`}>
          {a.action === "free" ? "free" : `${a.action} action`}
        </span>
      </div>
      <p>{a.description}</p>
      {play && (
        <div className="row">
          {a.target && (
            <select aria-label={`Target of ${a.name}`} value={chosen}
              onChange={(e) => setTarget(e.target.value)}>
              {targets.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select>
          )}
          {a.needs_slot && (
            <select aria-label={`Slot for ${a.name}`} value={slot}
              onChange={(e) => setSlot(e.target.value)}>
              {Object.keys(c.spell_slots).map((s) => (
                <option key={s} value={s}>Level {s}</option>
              ))}
            </select>
          )}
          {cures && (
            <select aria-label={`Use of ${a.name}`} value={cure ? "cure" : "heal"}
              onChange={(e) => setCure(e.target.value === "cure")}>
              <option value="heal">Heal</option>
              <option value="cure">Cure a disease or poison (5)</option>
            </select>
          )}
          {a.needs_amount && !(cures && cure) && (
            <input type="number" aria-label={`Amount for ${a.name}`} min={1}
              max={pool?.left ?? 1} value={amount} onChange={(e) => setAmount(e.target.value)} />
          )}
          <button disabled={blocked} aria-label={`Use ${a.name}`}
            onClick={() => play.onUse({
              ability: a.key,
              target_id: a.target ? chosen : "",
              slot: a.needs_slot ? Number(slot) : 0,
              amount: a.needs_amount && !(cures && cure) ? Number(amount) : 0,
              ...(cures && cure && { cure }),
            })}>
            Use
          </button>
        </div>
      )}
    </li>
  );
}

const TABS = ["Stats", "Combat", "Spells", "Features", "Bag"] as const;
type Tab = (typeof TABS)[number];

/** The character as the server reports it. Nothing here can be edited: stats and
 * belongings change only through the story. */
export function CharacterSheet({
  character: c, rules, onDrop, onCopy, play, onShortcut, activeSpells = [], afflictions = [], onStopSpell,
  onAutoShield, onAutoCounterspell, onAutoCuttingWords, onAutoThrowBack, onWear, swaps,
  sneaking = false,
}: {
  character: Character;
  rules: Rules;
  /** Every spell at work in the game; the sheet picks its own. */
  activeSpells?: ActiveSpell[];
  /** What monsters did to the party; the sheet picks its own. */
  afflictions?: Affliction[];
  /** Given, the character can let go of the spell they concentrate on. */
  onStopSpell?: () => void;
  /** Given, the player can let the server cast Shield when it stops a hit. */
  onAutoShield?: (on: boolean) => void;
  /** The same for Counterspell, when a creature casts. */
  onAutoCounterspell?: (on: boolean) => void;
  /** And for a bard's Cutting Words, when a creature hits. */
  onAutoCuttingWords?: (on: boolean) => void;
  /** And for a monk's ki, when they catch a missile. */
  onAutoThrowBack?: (on: boolean) => void;
  /** Given, each item offers to be thrown away. */
  onDrop?: (itemId: string, quantity: number) => void;
  onCopy?: (itemId: string) => void;
  /** Given, things can be put on and taken off. */
  onWear?: (itemId: string, worn: boolean) => void;
  /** Given, class abilities can be used. */
  play?: Play;
  /** Given, attacks, spells and items offer to fill in the action bar. */
  onShortcut?: (shortcut: Omit<Shortcut, "n">) => void;
  /** Shown below the spells: swapping one for another. */
  swaps?: ReactNode;
  /** Stealth rolled before a fight still counts. */
  sneaking?: boolean;
}) {
  const [tab, setTab] = useState<Tab>("Stats");
  const { confirm, dialog } = useConfirm();
  const drop = async (id: string, name: string, quantity: number) => {
    if (await confirm(`Throw away ${quantity} × ${name}? It is gone for good.`, "Throw away")) {
      onDrop?.(id, quantity);
    }
  };
  const copy = async (item: Item) => {
    if (!item.copy) return;
    const question = `Copy ${item.name} into your spellbook? It costs ${item.copy.price_gp} gp and takes `
      + `an Arcana check against DC ${item.copy.dc}. The gold and the scroll are gone even if it fails.`;
    if (await confirm(question, "Copy it")) onCopy?.(item.id);
  };
  const atWill = c.at_will ?? [];
  const daily = c.daily_spells ?? [];
  const spells = [...new Set([...c.spells, ...c.feat_spells, ...atWill, ...daily])]
    .map((key) => ({ key, spell: rules.spells[key] }))
    .sort((a, b) => (a.spell?.level ?? 0) - (b.spell?.level ?? 0));
  const tabs = TABS.filter((t) => t !== "Spells" || spells.length > 0);
  const casting = c.spellcasting;
  const effects = Object.entries(c.effects ?? {})
    .filter(([key]) => !TOLD_ELSEWHERE.includes(key));
  const enchantments = activeSpells.filter((s) => s.targets.includes(c.id));
  const held = activeSpells.find((s) => s.caster_id === c.id && s.concentration);
  const casterOf = (s: ActiveSpell) =>
    s.caster_id === c.id ? "" : s.caster
      || (play?.characters.find((x) => x.id === s.caster_id)?.name ?? "");
  const suffered = afflictions.filter((a) => a.target_id === c.id);
  const spellName = (key: string) => rules.spells[key]?.name ?? label(key);
  const hurt = c.hp <= c.max_hp / 4 ? "low" : c.hp <= c.max_hp / 2 ? "half" : "";

  const panel = (name: Tab, children: ReactNode) => (
    <div role="tabpanel" id={`sheet-panel-${name}`} aria-labelledby={`sheet-tab-${name}`}
      aria-label={name} hidden={tab !== name} className="tab-panel">
      {children}
    </div>
  );
  // Arrow keys, Home and End move between tabs, as people expect of a tab list.
  const onTabKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const at = tabs.indexOf(tab);
    const next = event.key === "ArrowRight" ? (at + 1) % tabs.length
      : event.key === "ArrowLeft" ? (at - 1 + tabs.length) % tabs.length
        : event.key === "Home" ? 0
          : event.key === "End" ? tabs.length - 1 : -1;
    if (next < 0) return;
    event.preventDefault();
    setTab(tabs[next]);
    event.currentTarget.querySelectorAll<HTMLElement>('[role="tab"]')[next]?.focus();
  };

  return (
    <section className="panel sheet" aria-label="Character sheet">
      <div className="hero">
        <span className="crest" aria-hidden="true">{c.class_label.slice(0, 2)}</span>
        <div>
          <h2>{c.name}</h2>
          <p>Level {c.level} {c.class_label} ({c.subclass_label})</p>
          <small>
            {c.race_label} ({c.subrace_label}) &middot; {c.background_label} &middot;{" "}
            {c.alignment_label}
          </small>
        </div>
      </div>

      <div className={`health ${hurt}`}>
        <div className="bar" aria-hidden="true">
          <span style={{ width: `${(100 * c.hp) / c.max_hp}%` }} />
        </div>
        <p className="hp" data-testid="hp">
          {c.hp} / {c.max_hp} HP
          {c.effects?.drained && ` (maximum lowered by ${c.effects.drained})`}
          {c.temp_hp > 0 && ` (+${c.temp_hp} temporary)`} &middot; AC{" "}
          {c.armor_class}
        </p>
      </div>
      {c.status !== "ok" && (
        <p className="error">
          {label(c.status)} &middot; death saves {c.death_successes} passed, {c.death_failures}{" "}
          failed
        </p>
      )}
      {(c.conditions.length > 0 || suffered.length > 0 || effects.length > 0 || sneaking) && (
        <>
          <p className="chips">
            {c.conditions.length > 0 && (
              <span className="chip bad">Conditions: {c.conditions.map(label).join(", ")}</span>
            )}
            {sneaking && (
              <span className="chip good" title="Creatures you meet next may be surprised">
                Sneaking
              </span>
            )}
            {effects.map(([key, value]) => (
              <span key={key} className={`chip ${BAD_EFFECTS.includes(key) ? "bad" : "good"}`}>
                {effectText(key, value)}
              </span>
            ))}
          </p>
          {suffered.map((a, i) => (
            <p key={i} className="subtitle">
              {a.rouses ? `Charmed by ${a.source} (${a.name})` : [
                a.name && !a.conditions.includes("petrified")
                  ? a.name.charAt(0).toUpperCase() + a.name.slice(1)
                  : a.conditions.map(label).join(", "),
                a.spell && (a.conditions.length ? `by ${spellName(a.spell)}` : spellName(a.spell)),
                a.source && `from ${a.source}`,
              ].filter(Boolean).join(" ")}. {[...harmNotes(a), wayOut(a)].join(". ")}.
            </p>
          ))}
          {c.conditions.map((key) => (
            <About key={key} name={label(key)} text={rules.condition_descriptions?.[key]} />
          ))}
        </>
      )}

      {(enchantments.length > 0 || held) && (
        <div role="group" aria-label="Spells at work">
          <p className="chips">
            {enchantments.map((s, i) => (
              <span key={i} className={`chip ${s.helps ? "good" : "bad"}`} title={s.about}>
                {s.name}{s.left ? ` (${s.left})` : ""}{casterOf(s) && ` from ${casterOf(s)}`}
              </span>
            ))}
          </p>
          {held && (
            <p>
              Concentrating on {held.name}{" "}
              {onStopSpell && (
                <button type="button" className="quiet" onClick={onStopSpell}
                  aria-label={`Stop concentrating on ${held.name}`}>
                  Stop
                </button>
              )}
            </p>
          )}
        </div>
      )}

      <div className="stats">
        <Stat name="Armor" value={c.armor_class} hint="Armor Class" />
        {c.initiative !== undefined && <Stat name="Initiative" value={signed(c.initiative)} />}
        {c.speed !== undefined && <Stat name="Speed" value={`${c.speed} ft`} />}
        <Stat name="Proficiency" value={signed(c.proficiency_bonus)} />
        {c.passive_perception !== undefined && (
          <Stat name="Passive" value={c.passive_perception} hint="Passive Perception" />
        )}
        <Stat name="Hit dice" value={`${c.hit_dice_remaining}/${c.level}`}
          hint={`d${c.hit_die}`} />
      </div>

      <div className="xp">
        <p data-testid="xp">
          Experience: {c.xp}
          {c.next_level_xp ? ` / ${c.next_level_xp} XP for level ${c.level + 1}` : " XP (top level)"}
        </p>
        {c.next_level_xp && (
          <meter min={0} max={c.next_level_xp} value={Math.min(c.xp, c.next_level_xp)}
            aria-label="Experience towards the next level" />
        )}
      </div>

      <Resources character={c} />

      <div className="tabs" role="tablist" aria-label="Sheet sections" onKeyDown={onTabKey}>
        {tabs.map((t) => (
          <button key={t} role="tab" id={`sheet-tab-${t}`} aria-controls={`sheet-panel-${t}`}
            aria-selected={tab === t} tabIndex={tab === t ? 0 : -1} onClick={() => setTab(t)}>
            {t}
          </button>
        ))}
      </div>

      {panel("Stats", (
        <>
          <div className="abilities">
            {ABILITIES.map((ability) => {
              const proficient = c.proficiencies?.saves.includes(ability);
              return (
                <div key={ability} className="ability"
                  title={rules.ability_descriptions?.[ability]}>
                  <span>{ability.toUpperCase()}</span>
                  <strong data-testid={`mod-${ability}`}>{signed(c.modifiers[ability])}</strong>
                  <span className="score" data-testid={`score-${ability}`}>
                    {c.scores?.[ability] ?? c.abilities[ability]}
                  </span>
                  {c.scores && c.scores[ability] !== c.abilities[ability] && (
                    <small title="Raised by something you wear">own {c.abilities[ability]}</small>
                  )}
                  <small className={proficient ? "proficient" : ""}>
                    save {signed(c.saving_throws[ability])}
                  </small>
                </div>
              );
            })}
          </div>
          <h3>Skills</h3>
          <ul className="skills">
            {Object.entries(c.skills).map(([skill, value]) => {
              const proficient = c.proficient_skills.includes(skill);
              return (
                <li key={skill} className={proficient ? "proficient" : ""}
                  title={rules.skill_descriptions?.[skill]}>
                  <i className={proficient ? "pip full" : "pip"} role="img"
                    aria-label={proficient ? "proficient" : "not proficient"} />
                  {label(skill)} <span>{signed(value)}</span>
                </li>
              );
            })}
          </ul>
          <h3>Proficiencies</h3>
          <dl className="facts">
            {c.proficiencies && (
              <>
                <dt>Armor</dt>
                <dd>{c.proficiencies.armor.join(", ") || "None"}</dd>
                <dt>Weapons</dt>
                <dd>{c.proficiencies.weapons}</dd>
                <dt>Saves</dt>
                <dd>{c.proficiencies.saves.map((s) => s.toUpperCase()).join(", ")}</dd>
              </>
            )}
            {c.masteries.length > 0 && (
              <>
                <dt>Masteries</dt>
                <dd>{c.masteries.map(label).join(", ")}</dd>
              </>
            )}
          </dl>
          <p
            title={(c.languages ?? [])
              .map((key, i) => `${c.language_labels[i]}\n${rules.language_descriptions?.[key] ?? ""}`)
              .join("\n\n")}
          >
            Languages: {c.language_labels.join(", ")}
          </p>
        </>
      ))}

      {panel("Combat", (
        <>
          <h3>Attacks{(c.attacks_per_action ?? 1) > 1 && " (twice per action)"}</h3>
          <ul className="attacks">
            {(c.attacks ?? []).map((a, i) => (
              <li key={`${a.name}${i}`}>
                <strong>{a.name}</strong>
                <span title="Attack bonus">{signed(a.to_hit)} to hit</span>
                <span title="Damage">{a.damage}</span>
                {(a.strikes ?? 1) > (c.attacks_per_action ?? 1) && <small>twice per action</small>}
                {a.mastery && (
                  <small className="proficient" title={rules.masteries[a.mastery]}>
                    {label(a.mastery)}
                  </small>
                )}
                {onShortcut && (
                  <button className="quiet drop" aria-label={`Attack with ${a.name}`}
                    onClick={() => onShortcut({ kind: "attack", choice: { weapon: a.name } })}>
                    Attack
                  </button>
                )}
              </li>
            ))}
          </ul>
          <h3>Class abilities</h3>
          {(c.abilities_available ?? []).length === 0 ? (
            <p className="subtitle">Nothing limited to spend at this level.</p>
          ) : (
            <ul className="ability-cards">
              {c.abilities_available!.map((a) => (
                <AbilityCard key={a.key} ability={a} character={c} play={play} />
              ))}
            </ul>
          )}
          {onAutoCuttingWords && c.class_name === "bard" && c.subclass === "lore" && c.level >= 3 && (
            <label className="check">
              <input type="checkbox" checked={Boolean(c.auto_cutting_words)}
                onChange={(e) => onAutoCuttingWords(e.target.checked)} />{" "}
              Use Cutting Words when a die could spoil a creature&apos;s hit (spends an inspiration)
            </label>
          )}
          {onAutoThrowBack && c.class_name === "monk" && c.level >= 3 && (
            <label className="check">
              <input type="checkbox" checked={Boolean(c.auto_throw_back)}
                onChange={(e) => onAutoThrowBack(e.target.checked)} />{" "}
              Throw a caught missile back at whoever sent it (spends 1 ki)
            </label>
          )}
          {play && play.enemies.length > 0 && (
            <small>In a fight: one bonus action each turn, used before your action.</small>
          )}
        </>
      ))}

      {spells.length > 0 && panel("Spells", (
        <>
          {casting && (
            <div className="stats">
              <Stat name="Ability" value={casting.ability.toUpperCase()} />
              <Stat name="Save DC" value={casting.save_dc} />
              <Stat name="Spell attack" value={signed(casting.attack)} />
            </div>
          )}
          {c.feat_spells.length > 0 && (
            <p>
              <small>
                From your feat: {c.feat_spells.map((k) => rules.spells[k]?.name ?? k).join(", ")}.
                Free casting {c.feat_cast_used ? "used until a long rest" : "available"}.
              </small>
            </p>
          )}
          {onAutoShield && spells.some((s) => s.key === "shield") && (
            <label className="check">
              <input type="checkbox" checked={Boolean(c.auto_shield)}
                onChange={(e) => onAutoShield(e.target.checked)} />{" "}
              Cast Shield when it would stop a hit (uses your lowest spell slot)
            </label>
          )}
          {onAutoCounterspell && c.spells.includes("counterspell") && (
            <label className="check">
              <input type="checkbox" checked={Boolean(c.auto_counterspell)}
                onChange={(e) => onAutoCounterspell(e.target.checked)} />{" "}
              Cast Counterspell when a creature casts a spell, except cantrips (uses a level 3 slot)
            </label>
          )}
          <ul className="spells">
            {spells.map(({ key, spell }) => (
              <li key={key}>
                <span>{spell?.name ?? key}</span>
                <small>{spell?.level ? `level ${spell.level}` : "cantrip"}</small>
                {atWill.includes(key) && <span className="tag">at will</span>}
                {daily.includes(key) && !c.spells.includes(key) && (
                  <span className="tag">once a day</span>
                )}
                {spell?.kind && spell.kind !== "utility" && (
                  <span className="tag" title={spell.effect}>{spellHint(spell)}</span>
                )}
                {onShortcut && !spell?.reaction && (
                  <button className="quiet drop" aria-label={`Cast ${spell?.name ?? key}`}
                    onClick={() => onShortcut({ kind: "cast", choice: { spell: key } })}>
                    Cast
                  </button>
                )}
                <About name={spell?.name ?? key} text={spell?.description} />
              </li>
            ))}
          </ul>
          {swaps}
        </>
      ))}

      {panel("Features", (
        <>
          <p title={c.feat_description}>Feat: {c.feat_label}</p>
          <p><small>{c.feat_description}</small></p>
          <h3>Traits and features</h3>
          <ul className="traits">{c.traits.map((trait) => <li key={trait}>{trait}</li>)}</ul>
          <About name={c.alignment_label} text={rules.alignment_descriptions?.[c.alignment ?? ""]} />
          <Passages
            title="Race traits (rulebook)"
            notes={[
              ...(rules.race_traits?.[c.race] ?? []),
              ...(rules.subrace_traits?.[c.subrace ?? ""] ?? []),
            ]}
          />
          <Passages
            title="Class features (rulebook)"
            notes={[
              ...(rules.class_features?.[c.class_name] ?? []),
              ...(rules.subclass_features?.[c.subclass ?? ""] ?? []),
            ]
              .filter((f) => f.level <= c.level)
              .sort((a, b) => a.level - b.level)
              .map((f) => ({ name: `Level ${f.level}: ${f.name}`, text: f.text }))}
          />
        </>
      ))}

      {panel("Bag", (
        <Bag character={c} rules={rules} fighting={Boolean(play?.enemies.length)}
          onDrop={onDrop && drop} onWear={onWear} onCopy={onCopy && copy}
          onShortcut={onShortcut} />
      ))}
      {dialog}
    </section>
  );
}
