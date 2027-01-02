import { useState } from "react";
import { api, type Character, type Seat, type Snapshot } from "../api";

/** What is left of this turn: the action, the bonus action and the reaction. */
export function TurnMarks({ snapshot, character }: { snapshot: Snapshot; character: Character }) {
  const { acted, bonus_used, reacted, extra_actions } = snapshot.encounter;
  const marks: [string, boolean][] = [
    [extra_actions ? "Two actions" : "Action", Boolean(acted)],
    ["Bonus action", Boolean(bonus_used)],
    ["Reaction", Boolean(reacted?.includes(character.id))],
  ];
  return (
    <ul className="turn-marks" aria-label="Left in this turn">
      {marks.map(([name, used]) => (
        <li key={name} className={used ? "used" : ""}>
          <span aria-hidden="true">{used ? "○" : "●"}</span> {name}
          <span className="sr-only">{used ? ", used" : ", available"}</span>
        </li>
      ))}
    </ul>
  );
}

/** After the action: the class abilities that can follow it as a bonus action. */
export function BonusAbilities({ seat, snapshot, character, foes, disabled, send }: {
  seat: Seat;
  snapshot: Snapshot;
  character: Character;
  foes: { id: string; name: string }[];
  disabled: boolean;
  send: (request: () => Promise<unknown>) => void;
}) {
  const [targets, setTargets] = useState<Record<string, string>>({});
  const open = snapshot.encounter.bonus_options ?? [];
  const abilities = (character.abilities_available ?? [])
    .filter((a) => a.action === "bonus" && open.includes(a.name));
  return abilities.map((ability) => {
    const choices = ability.target === "enemy" ? foes
      : ability.target ? snapshot.characters.filter((c) => c.id !== character.id) : [];
    const target = choices.find((t) => t.id === targets[ability.key])?.id ?? choices[0]?.id ?? "";
    return (
      <div key={ability.key} className="row">
        <button type="button" disabled={disabled || Boolean(ability.target && !target)}
          title={ability.description}
          onClick={() => send(() => api("/character/abilities", {
            token: seat.token,
            body: { ability: ability.key, target_id: target, slot: 0, amount: 0 },
          }))}>
          {ability.name}
        </button>
        {ability.target && (
          <select aria-label={`Target of ${ability.name} as a bonus action`} value={target}
            onChange={(e) => setTargets({ ...targets, [ability.key]: e.target.value })}>
            {choices.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
        )}
      </div>
    );
  });
}
