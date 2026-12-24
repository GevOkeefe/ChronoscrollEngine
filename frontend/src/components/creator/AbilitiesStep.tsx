import { ABILITIES, signed, type Ability, type Rules } from "../../api";
import type { Build, Draft } from "./build";

export function AbilitiesStep({ rules, draft, build, rolls, busy, onRoll, update }: {
  rules: Rules;
  draft: Draft;
  build: Build;
  rolls: number[][];
  busy: boolean;
  onRoll: () => void;
  update: (change: Partial<Draft>) => void;
}) {
  const { assignment } = draft;
  const scores = rolls[draft.rollSet];
  const assign = (ability: Ability, index: number) => {
    // Each rolled number is used once, so picking a used one swaps the two.
    const other = ABILITIES.find((a) => assignment[a] === index)!;
    update({ assignment: { ...assignment, [other]: assignment[ability], [ability]: index } });
  };
  return (
    <fieldset>
      <legend>Ability scores (4d6, lowest die dropped)</legend>
      <div className="row">
        <button type="button" onClick={onRoll} disabled={busy || rolls.length >= rules.max_roll_sets}>
          Roll dice ({rules.max_roll_sets - rolls.length} left)
        </button>
        {rolls.map((set, index) => (
          <label key={index} className="roll-set">
            <input type="radio" name="roll-set" checked={draft.rollSet === index}
              onChange={() => update({ rollSet: index })} />
            {set.join(", ")}
          </label>
        ))}
      </div>
      {scores && (
        <div className="abilities">
          {ABILITIES.map((ability) => {
            const bonus = (build.race.bonuses[ability] ?? 0) + (build.subrace.bonuses[ability] ?? 0);
            const total = Math.min(20, scores[assignment[ability]] + bonus);
            return (
              <label key={ability}>
                {ability.toUpperCase()}
                <select aria-label={`${ability.toUpperCase()} roll`} value={assignment[ability]}
                  onChange={(e) => assign(ability, Number(e.target.value))}>
                  {scores.map((value, index) => <option key={index} value={index}>{value}</option>)}
                </select>
                <small>
                  {bonus > 0 && `${signed(bonus)} racial = `}{total} ({signed(Math.floor((total - 10) / 2))})
                </small>
              </label>
            );
          })}
        </div>
      )}
    </fieldset>
  );
}
