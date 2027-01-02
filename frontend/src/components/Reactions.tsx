import type { ReactionMode, ReactionSetting } from "../api";

const MODES: Record<ReactionMode, string> = { off: "Off", auto: "Automatic", ask: "Ask me" };

/** What the character can do out of turn, and whether the server asks first. */
export function Reactions({ reactions, onChange }: {
  reactions: ReactionSetting[];
  /** Without it the settings can only be read. */
  onChange?: (reaction: string, mode: ReactionMode) => void;
}) {
  return (
    <>
      <h3>Reactions</h3>
      <ul className="ability-cards reactions">
        {reactions.map((r) => (
          <li key={r.key} className="ability-card">
            <div className="ability-head">
              <strong>{r.name}</strong>
              {onChange ? (
                <select aria-label={`${r.name}: when to use it`} value={r.mode}
                  onChange={(e) => onChange(r.key, e.target.value as ReactionMode)}>
                  {r.modes.map((mode) => <option key={mode} value={mode}>{MODES[mode]}</option>)}
                </select>
              ) : <span className="tag">{MODES[r.mode]}</span>}
            </div>
            <p>{r.about}{r.cost && ` Costs ${r.cost}.`}</p>
          </li>
        ))}
      </ul>
      <small>One reaction a round. If you do not answer in time, the game goes on without it.</small>
    </>
  );
}
