import { api, useRequest, type Snapshot } from "../api";

const CHOICES: [string, string][] = [["off", "Off"], ["sometimes", "Sometimes"], ["often", "Often"]];

/** The host's choice of how often the server lets creatures cross the party's path. */
export function EncounterPicker({ snapshot, token, isHost }: {
  snapshot: Snapshot;
  token: string;
  isHost: boolean;
}) {
  const { busy, error, run } = useRequest();
  if (!isHost) return null;
  return (
    <span className="model">
      <label title="While you travel, creatures that fit the place may appear by chance. Never in a village or when somebody is badly hurt. The story can bring creatures in with every setting.">
        Encounters on the road{" "}
        <select
          value={snapshot.session.encounters ?? "sometimes"}
          disabled={busy}
          onChange={(e) => run(() => api(`/session/${snapshot.session.id}/encounters`, {
            token, method: "PATCH", body: { encounters: e.target.value },
          }))}
        >
          {CHOICES.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
        </select>
      </label>
      {error && <span className="error" role="alert">{error}</span>}
    </span>
  );
}
