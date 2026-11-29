import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  accountStore, api, ApiError, label, useRequest, type Joined, type Seat,
} from "../api";

interface Game {
  session_id: string;
  title: string;
  is_host: boolean;
  player_name: string;
  character: { name: string; class_name: string; level: number } | null;
  last_played: string;
}

/** Log in to keep characters, and take up a seat again from any browser. */
export function AccountPanel({ seats, onJoined, onUser }: {
  /** Seats this browser already holds; logging in saves them to the account. */
  seats: Seat[];
  onJoined: (result: Joined) => void;
  onUser: (username: string) => void;
}) {
  const [account, setAccount] = useState(() => accountStore.read());
  const [games, setGames] = useState<Game[]>([]);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [note, setNote] = useState("");
  const { busy, error, run } = useRequest();

  const load = useCallback(async () => {
    try {
      const me = await api<{ username: string; games: Game[] }>("/account/me");
      setGames(me.games);
      onUser(me.username);
    } catch (problem) {
      if (problem instanceof ApiError && problem.status === 401) {
        accountStore.clear();
        setAccount(null);
      }
      throw problem;
    }
  }, [onUser]);

  useEffect(() => {
    if (account) run(load);
  }, [account, load, run]);

  const enter = (path: "login" | "register") => run(async () => {
    const result = await api<{ account_token: string; username: string }>(`/account/${path}`, {
      body: { username, password },
    });
    accountStore.save({ token: result.account_token, username: result.username });
    // Keep what this browser was already playing. A seat that is gone is skipped.
    for (const seat of seats) {
      await api("/account/claim", { token: seat.token, method: "POST" }).catch(() => null);
    }
    setPassword("");
    setAccount(accountStore.read());
  });

  if (!account) {
    const submit = (event: FormEvent) => {
      event.preventDefault();
      enter("login");
    };
    const ready = username.trim().length >= 3 && password.length > 0;
    return (
      <form className="panel account" onSubmit={submit} aria-label="Account">
        <h2>Log in</h2>
        <small>Optional. An account lets you return to your characters from any browser.</small>
        <div className="row">
          <label>
            Username
            <input value={username} maxLength={32} autoComplete="username"
              onChange={(e) => setUsername(e.target.value)} />
          </label>
          <label>
            Password
            <input type="password" value={password} maxLength={128}
              autoComplete="current-password" onChange={(e) => setPassword(e.target.value)} />
          </label>
        </div>
        <div className="row">
          <button disabled={busy || !ready}>Log in</button>
          <button type="button" className="quiet"
            disabled={busy || !ready || password.length < 8}
            onClick={() => enter("register")}>
            Create account
          </button>
        </div>
        <small>
          A new password needs 8 characters or more. Do not reuse one from elsewhere: on a
          local network it travels unencrypted.
        </small>
        {error && <p className="error" role="alert">{error}</p>}
      </form>
    );
  }

  return (
    <section className="panel account" aria-label="Account">
      <h2>Welcome, {account.username}</h2>
      {games.length === 0 ? (
        <p className="subtitle">Games you create or join now are saved to your account.</p>
      ) : (
        <ul className="games">
          {games.map((g) => (
            <li key={g.session_id}>
              <span>
                <strong>{g.title}</strong>
                {g.is_host && " (host)"}
                <br />
                <small>
                  {g.character
                    ? `${g.character.name}, level ${g.character.level} ${label(g.character.class_name)}`
                    : "No character yet"}
                  {" · "}{new Date(g.last_played).toLocaleDateString()}
                </small>
              </span>
              <button disabled={busy} aria-label={`Continue ${g.title}`}
                onClick={() => run(async () => onJoined(
                  await api<Joined>(`/account/games/${g.session_id}/resume`, { method: "POST" }),
                ))}>
                Continue
              </button>
            </li>
          ))}
        </ul>
      )}
      <details>
        <summary>Change password</summary>
        <div className="row">
          <label>
            Current password
            <input type="password" value={password} autoComplete="current-password"
              onChange={(e) => setPassword(e.target.value)} />
          </label>
          <label>
            New password
            <input type="password" value={newPassword} autoComplete="new-password"
              onChange={(e) => setNewPassword(e.target.value)} />
          </label>
          <button disabled={busy || !password || newPassword.length < 8}
            onClick={() => run(async () => {
              await api("/account/password", {
                body: { current_password: password, new_password: newPassword },
              });
              setPassword("");
              setNewPassword("");
              setNote("Password changed. Other devices were logged out.");
            })}>
            Change
          </button>
        </div>
        {note && <p className="notice">{note}</p>}
      </details>
      <button className="quiet" disabled={busy} onClick={() => run(async () => {
        await api("/account/logout", { method: "POST" }).catch(() => null);
        accountStore.clear();
        setAccount(null);
        setGames([]);
      })}>
        Log out
      </button>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
