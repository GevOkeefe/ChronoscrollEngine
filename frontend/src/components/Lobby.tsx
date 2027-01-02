import { useCallback, useState, type FormEvent } from "react";
import { api, useRequest, type Joined, type Seat } from "../api";
import { AccountPanel } from "./Account";
import { useConfirm } from "./Confirm";

/** A join code from the page address (`?code=ABCD1234`), if it looks like one. */
export function codeFromAddress(search: string): string {
  const code = new URLSearchParams(search).get("code") ?? "";
  return /^[A-Za-z0-9]{1,12}$/.test(code) ? code.toUpperCase() : "";
}

export function Lobby({ recent, onResume, onForget, onJoined }: {
  /** Games this browser holds a seat in, newest first. */
  recent: Seat[];
  onResume: (seat: Seat) => void;
  onForget: (seat: Seat) => void;
  onJoined: (result: Joined) => void;
}) {
  const [name, setName] = useState("");
  const [title, setTitle] = useState("");
  const [code, setCode] = useState(() => codeFromAddress(window.location.search));
  const [action, setAction] = useState<"create" | "join" | null>(null);
  const { busy, error, run } = useRequest();
  const { confirm, dialog } = useConfirm();
  // A logged-in player starts with their username as the name, unless they typed one.
  const suggest = useCallback((username: string) => setName((n) => n || username), []);

  const submit = (kind: "create" | "join", path: string, body: unknown) =>
    (event: FormEvent) => {
      event.preventDefault();
      setAction(kind);
      run(async () => {
        const result = await api<Joined>(path, { body });
        // The invite has done its job; do not offer the same code again next time.
        if (kind === "join" && window.location.search) {
          window.history.replaceState(null, "", window.location.pathname);
        }
        onJoined(result);
      });
    };

  const forget = async (seat: Seat) => {
    const question =
      `Forget “${seat.title}” on this browser? Unless the seat is saved to an account, ` +
      "you cannot come back to it as the same player.";
    if (await confirm(question, "Forget")) onForget(seat);
  };

  return (
    <main className="lobby">
      <img className="logo" src="/logo.svg" alt="" />
      <h1>Chronoscroll Engine</h1>
      <p className="subtitle">A companion for your adventures, with an AI Dungeon Master.</p>
      {recent.length > 0 && (
        <section className="panel" aria-label="Your games on this browser">
          <h2>Your games on this browser</h2>
          <ul className="games">
            {recent.map((seat) => (
              <li key={seat.sessionId}>
                <strong>{seat.title}</strong>
                <span className="row">
                  <button aria-label={`Resume ${seat.title}`} onClick={() => onResume(seat)}>
                    Resume
                  </button>
                  <button className="quiet" aria-label={`Forget ${seat.title}`}
                    onClick={() => forget(seat)}>
                    Forget
                  </button>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <AccountPanel seats={recent} onJoined={onJoined} onUser={suggest} />
      <label>
        Your name
        <input value={name} maxLength={40} onChange={(e) => setName(e.target.value)} />
      </label>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="lobby-forms">
        <form
          className="panel"
          onSubmit={submit("create", "/session/new", { title, player_name: name })}
        >
          <h2>Start a new game</h2>
          <label>
            Adventure title
            <input required value={title} maxLength={80} onChange={(e) => setTitle(e.target.value)} />
          </label>
          <button disabled={busy || !name.trim()}>
            {busy && action === "create" ? "Creating…" : "Create game"}
          </button>
        </form>
        <form
          className="panel"
          onSubmit={submit("join", "/session/join", { join_code: code, player_name: name })}
        >
          <h2>Join a game</h2>
          <label>
            Join code
            <input required value={code} maxLength={12} onChange={(e) => setCode(e.target.value.toUpperCase())} />
          </label>
          <button disabled={busy || !name.trim()}>
            {busy && action === "join" ? "Joining…" : "Join"}
          </button>
        </form>
      </div>
      {dialog}
    </main>
  );
}
