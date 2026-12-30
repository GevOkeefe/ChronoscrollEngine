import { useState } from "react";
import {
  ABILITIES, api, spellHint, useRequest, type Ability, type Character, type Rules,
} from "../api";

const NAMES: Record<Ability, string> = {
  str: "Strength", dex: "Dexterity", con: "Constitution",
  int: "Intelligence", wis: "Wisdom", cha: "Charisma",
};
const MAX_SCORE = 20;

/** Offered when the character has the experience for the next level. */
export function LevelUp({ character, rules, token, disabled }: {
  character: Character;
  rules: Rules;
  token: string;
  disabled: boolean;
}) {
  const [picked, setPicked] = useState<string[]>([]);
  // Ability Score Improvement: +2 to one ability, or +1 to two different ones.
  const [split, setSplit] = useState(false);
  const [first, setFirst] = useState<Ability | "">("");
  const [second, setSecond] = useState<Ability | "">("");
  const { busy, error, run } = useRequest();
  const offer = character.level_up;
  if (!offer) return null;

  const points = offer.ability_points ?? 0;
  const score = (a: Ability) => character.abilities[a];
  const raises: Partial<Record<Ability, number>> = !points ? {}
    : split ? Object.fromEntries([first, second].filter(Boolean).map((a) => [a, 1]))
    : first ? { [first]: 2 } : {};
  const fits = (a: Ability | "", by: number) => Boolean(a) && score(a as Ability) + by <= MAX_SCORE;
  const asiDone = !points || (split
    ? fits(first, 1) && fits(second, 1) && first !== second
    : fits(first, 2));
  const option = (a: Ability, by: number, taken?: string) => (
    <option key={a} value={a} disabled={score(a) + by > MAX_SCORE || a === taken}>
      {NAMES[a]} {score(a)} → {Math.min(score(a) + by, MAX_SCORE)}
    </option>
  );

  const groups = [
    { title: "New cantrips", count: offer.cantrips, options: offer.cantrip_options },
    { title: "New spells", count: offer.spells, options: offer.spell_options },
  ];
  const chosen = (options: string[]) => picked.filter((key) => options.includes(key));
  const complete = asiDone && groups.every((g) => chosen(g.options).length === g.count);

  return (
    <section className="panel level-up" aria-label="Level up">
      <h2>{character.name} can reach level {offer.level}</h2>
      {points > 0 && (
        <fieldset className="picker">
          <legend>Ability Score Improvement</legend>
          <label className="check">
            <input type="radio" name="asi" checked={!split} onChange={() => { setSplit(false); setSecond(""); }} />
            +2 to one ability
          </label>
          <label className="check">
            <input type="radio" name="asi" checked={split} onChange={() => setSplit(true)} />
            +1 to two abilities
          </label>
          <label>
            {split ? "First ability" : "Ability"}
            <select value={first} onChange={(e) => setFirst(e.target.value as Ability)}>
              <option value="">Choose…</option>
              {ABILITIES.map((a) => option(a, split ? 1 : 2, split ? second : undefined))}
            </select>
          </label>
          {split && (
            <label>
              Second ability
              <select value={second} onChange={(e) => setSecond(e.target.value as Ability)}>
                <option value="">Choose…</option>
                {ABILITIES.map((a) => option(a, 1, first))}
              </select>
            </label>
          )}
          <small>No score can go above 20. A higher Constitution modifier also raises your hit points for every level.</small>
        </fieldset>
      )}
      {groups.filter((g) => g.count > 0).map((group) => (
        <fieldset key={group.title} className="picker">
          <legend>{group.title}: {chosen(group.options).length}/{group.count}</legend>
          {group.options.map((key) => {
            const checked = picked.includes(key);
            const spell = rules.spells[key];
            return (
              <label key={key} title={spell?.effect}>
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={!checked && chosen(group.options).length >= group.count}
                  onChange={() =>
                    setPicked(checked ? picked.filter((k) => k !== key) : [...picked, key])
                  }
                />
                {spell?.name ?? key}
                {spell?.level ? <small> level {spell.level}</small> : null}
                {spell?.kind && <small> {spellHint(spell)}</small>}
              </label>
            );
          })}
        </fieldset>
      ))}
      <button
        disabled={disabled || busy || !complete}
        onClick={() =>
          run(() => api("/character/level-up", {
            token,
            body: {
              spells: groups.flatMap((g) => chosen(g.options)),
              ...(points > 0 && { abilities: raises }),
            },
          }))
        }
      >
        Level up
      </button>
      {disabled && <small> Finish the fight first.</small>}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
