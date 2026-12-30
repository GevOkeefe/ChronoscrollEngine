import { api, useRequest, type Snapshot } from "../api";

const CHOICES: [number, string][] = [
  [0, "Off"], [60, "1 minute"], [120, "2 minutes"], [300, "5 minutes"],
];

/** The host's limit on how long a player's turn in a fight may take. */
export function TurnTimerPicker({ snapshot, token, isHost }: {
  snapshot: Snapshot;
  token: string;
  isHost: boolean;
}) {
  const { busy, error, run } = useRequest();
  if (!isHost) return null;
  return (
    <div>
      <span className="model">
        <label>
          Turn timer{" "}
          <select
            value={snapshot.session.turn_seconds ?? 0}
            disabled={busy}
            onChange={(e) => run(() => api(`/session/${snapshot.session.id}/turn-timer`, {
              token, method: "PATCH", body: { seconds: Number(e.target.value) },
            }))}
          >
            {CHOICES.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
          </select>
        </label>
        {error && <span className="error" role="alert">{error}</span>}
      </span>
      <small>
        For fights with two or more players. When time is up the turn is skipped, which the
        Dungeon Master tells like any other turn. It pauses after a round in which nobody acts.
      </small>
    </div>
  );
}
