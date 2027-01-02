import { activeTurnId, type Snapshot } from "../api";
import { Sight } from "./Sight";
import { SpellTags } from "./SpellTags";
import { TurnClock, type TurnTime } from "./TurnClock";

/**
 * A compact view of the fight, kept next to the action bar so nobody has to scroll the
 * side column to see whose turn it is or how the enemies are doing. The Encounter panel
 * still holds the ways out of the fight.
 */
export function CombatStrip({ snapshot, clock, onNudge }: {
  snapshot: Snapshot;
  /** The time left for this turn, when the host has set a limit. */
  clock?: TurnTime | null;
  /** Given while another player's turn is up: reminds them, and only them. */
  onNudge?: () => void;
}) {
  const turnOf = activeTurnId(snapshot);
  if (!turnOf) return null;

  const { enemies, order = [], round } = snapshot.encounter;
  const standing = enemies.filter((e) => e.hp > 0);
  const nameOf = (id: string) =>
    snapshot.characters.find((c) => c.id === id)?.name
    ?? standing.find((e) => e.id === id)?.name;
  // Defeated enemies and companions that have no name here drop out of the order.
  const queue = order.filter((entry) => nameOf(entry.id));

  return (
    <section className="panel combat-strip" aria-label="Combat">
      <p>
        <strong>Round {round ?? 1}</strong>
        {" · "}
        {nameOf(turnOf) ?? "…"}&rsquo;s turn
        {clock && <>{" "}<TurnClock clock={clock} /></>}
        {onNudge && (
          <>
            {" "}
            <button type="button" className="quiet" onClick={onNudge}>
              Nudge {nameOf(turnOf)}
            </button>
          </>
        )}
      </p>
      <ol className="turn-chips" aria-label="Turn order">
        {queue.map((entry) => (
          <li
            key={entry.id}
            className={`${entry.side} ${entry.id === turnOf ? "current" : ""}`}
            aria-current={entry.id === turnOf ? "step" : undefined}
          >
            {nameOf(entry.id)}
          </li>
        ))}
      </ol>
      <ul className="enemy-bars" aria-label="Enemies">
        {standing.map((enemy) => (
          <li key={enemy.id}>
            <span>{enemy.name}<Sight enemy={enemy} /></span>
            <meter
              min={0} max={enemy.max_hp} value={enemy.hp}
              aria-label={`${enemy.name} hit points`}
            />
            <small>{enemy.hp}/{enemy.max_hp}</small>
            <SpellTags spells={snapshot.spells} id={enemy.id} />
          </li>
        ))}
      </ul>
    </section>
  );
}
