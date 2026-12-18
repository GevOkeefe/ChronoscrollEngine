import { api, useRequest, type Snapshot } from "../api";

/** Who runs the game: the AI, or one of the players. */
export function DmPicker({ snapshot, token, isHost }: {
  snapshot: Snapshot;
  token: string;
  isHost: boolean;
}) {
  const { busy, error, run } = useRequest();
  const current = snapshot.session.dm_player_id ?? "";
  const name = snapshot.players.find((p) => p.id === current)?.display_name;

  if (!isHost) {
    return name ? <span className="model">Dungeon Master: {name}</span> : null;
  }
  return (
    <span className="model">
      <label>
        Dungeon Master{" "}
        <select
          value={current}
          disabled={busy}
          onChange={(e) => run(() => api(`/session/${snapshot.session.id}/dm`, {
            token,
            body: { player_id: e.target.value || null, auto_monsters: false },
          }))}
        >
          <option value="">AI</option>
          {snapshot.players.map((p) => (
            <option key={p.id} value={p.id}>
              {p.display_name}{p.is_host ? " (you)" : ""}
            </option>
          ))}
        </select>
      </label>
      {error && <span className="error" role="alert">{error}</span>}
    </span>
  );
}
