import { useCallback, useState, type FormEvent } from "react";
import { api, useRequest, type Joined, type Seat } from "../api";
import { AccountPanel } from "./Account";

export function Lobby({ saved, onResume, onJoined }: {
  saved: Seat | null;
  onResume: (seat: Seat) => void;
  onJoined: (result: Joined) => void;
}) {
  const [name, setName] = useState("");
  const [title, setTitle] = useState("");
  const [code, setCode] = useState("");
  const { busy, error, run } = useRequest();
  // A logged-in player starts with their username as the name, unless they typed one.
  const suggest = useCallback((username: string) => setName((n) => n || username), []);

  const submit = (path: string, body: unknown) => (event: FormEvent) => {
    event.preventDefault();
    run(async () => onJoined(await api<Joined>(path, { body })));
  };

  return (
    <main className="lobby">
      <h1>Chronoscroll Engine</h1>
      <p className="subtitle">A companion for your adventures, with an AI Dungeon Master.</p>
      {saved && (
        <button onClick={() => onResume(saved)}>Resume &ldquo;{saved.title}&rdquo;</button>
      )}
      <AccountPanel seats={saved ? [saved] : []} onJoined={onJoined} onUser={suggest} />
      <label>
        Your name
        <input value={name} maxLength={40} onChange={(e) => setName(e.target.value)} />
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="lobby-forms">
        <form className="panel" onSubmit={submit("/session/new", { title, player_name: name })}>
          <h2>Start a new game</h2>
          <label>
            Adventure title
            <input required value={title} maxLength={80} onChange={(e) => setTitle(e.target.value)} />
          </label>
          <button disabled={busy || !name.trim()}>Create game</button>
        </form>
        <form
          className="panel"
          onSubmit={submit("/session/join", { join_code: code, player_name: name })}
        >
          <h2>Join a game</h2>
          <label>
            Join code
            <input required value={code} maxLength={12} onChange={(e) => setCode(e.target.value.toUpperCase())} />
          </label>
          <button disabled={busy || !name.trim()}>Join</button>
        </form>
      </div>
    </main>
  );
}
