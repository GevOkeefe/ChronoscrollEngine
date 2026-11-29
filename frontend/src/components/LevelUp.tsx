import { useState } from "react";
import { api, useRequest, type Character, type Rules } from "../api";

/** Offered when the character has the experience for the next level. */
export function LevelUp({ character, rules, token, disabled }: {
  character: Character;
  rules: Rules;
  token: string;
  disabled: boolean;
}) {
  const [picked, setPicked] = useState<string[]>([]);
  const { busy, error, run } = useRequest();
  const offer = character.level_up;
  if (!offer) return null;

  const groups = [
    { title: "New cantrips", count: offer.cantrips, options: offer.cantrip_options },
    { title: "New spells", count: offer.spells, options: offer.spell_options },
  ];
  const chosen = (options: string[]) => picked.filter((key) => options.includes(key));
  const complete = groups.every((g) => chosen(g.options).length === g.count);

  return (
    <section className="panel level-up" aria-label="Level up">
      <h2>{character.name} can reach level {offer.level}</h2>
      {groups.filter((g) => g.count > 0).map((group) => (
        <fieldset key={group.title} className="picker">
          <legend>{group.title}: {chosen(group.options).length}/{group.count}</legend>
          {group.options.map((key) => {
            const checked = picked.includes(key);
            const spell = rules.spells[key];
            return (
              <label key={key}>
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
              </label>
            );
          })}
        </fieldset>
      ))}
      <button
        disabled={disabled || busy || !complete}
        onClick={() =>
          run(() => api("/character/level-up", {
            token, body: { spells: groups.flatMap((g) => chosen(g.options)) },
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
