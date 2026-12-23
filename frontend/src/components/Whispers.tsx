import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, useRequest, type Snapshot, type Whisper } from "../api";

/** Private messages between a human Dungeon Master and one player. Nobody else sees them. */
export function Whispers({ snapshot, whispers, token, playerId, disabled }: {
  snapshot: Snapshot;
  whispers: Whisper[];
  token: string;
  playerId: string;
  disabled: boolean;
}) {
  const [text, setText] = useState("");
  const [chosen, setChosen] = useState("");
  const { busy, error, run } = useRequest();
  const list = useRef<HTMLUListElement>(null);
  const latest = whispers[whispers.length - 1]?.id;
  useEffect(() => {
    if (list.current) list.current.scrollTop = list.current.scrollHeight;
  }, [latest]);

  const dm = snapshot.session.dm_player_id;
  if (!dm) return null; // only a person can be whispered to as DM
  const isDm = dm === playerId;
  const players = snapshot.players.filter((p) => p.id !== dm);
  // The DM picks a player; a player always writes to the DM.
  const to = isDm ? (players.some((p) => p.id === chosen) ? chosen : players[0]?.id ?? "") : dm;

  const send = (event: FormEvent) => {
    event.preventDefault();
    const message = text.trim();
    if (!message || !to || busy || disabled) return;
    run(async () => {
      await api(`/session/${snapshot.session.id}/whispers`, {
        token, body: { to_player_id: to, message },
      });
      setText("");
    });
  };

  return (
    <section className="panel chat whispers" aria-label="Whispers">
      <h2>Whispers</h2>
      <small>
        {isDm ? "Only you and the chosen player see these." : "Only you and the Dungeon Master see these."}
      </small>
      <ul ref={list} aria-live="polite">
        {whispers.length === 0 && <li className="subtitle">No whispers yet.</li>}
        {whispers.map((w) => (
          <li key={w.id} className={w.player_id === playerId ? "mine" : ""}>
            <strong>
              {w.player_id === playerId ? `You → ${w.to_name}` : `${w.name} → you`}:
            </strong>{" "}
            {w.text}
          </li>
        ))}
      </ul>
      <form onSubmit={send}>
        {isDm && (
          <label>
            To
            <select value={to} onChange={(e) => setChosen(e.target.value)}>
              {players.map((p) => <option key={p.id} value={p.id}>{p.display_name}</option>)}
            </select>
          </label>
        )}
        <input aria-label="Whisper" value={text} maxLength={500} disabled={disabled}
          placeholder={isDm ? "A secret for one player" : "A secret for the Dungeon Master"}
          onChange={(e) => setText(e.target.value)} />
        <button disabled={busy || disabled || !text.trim() || !to}>Whisper</button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
