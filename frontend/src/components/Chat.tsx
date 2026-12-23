import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, useRequest, type Snapshot } from "../api";

/** Talk among the players. A human Dungeon Master sees it too; the AI never does. */
export function Chat({ snapshot, token, playerId, disabled }: {
  snapshot: Snapshot;
  token: string;
  playerId: string;
  disabled: boolean;
}) {
  const [text, setText] = useState("");
  const { busy, error, run } = useRequest();
  const list = useRef<HTMLUListElement>(null);
  const messages = snapshot.chat ?? [];
  const latest = messages[messages.length - 1]?.id;

  // Keep the newest message in view without scrolling the rest of the page.
  useEffect(() => {
    if (list.current) list.current.scrollTop = list.current.scrollHeight;
  }, [latest]);

  const send = (event: FormEvent) => {
    event.preventDefault();
    const message = text.trim();
    if (!message || busy || disabled) return;
    run(async () => {
      await api(`/session/${snapshot.session.id}/chat`, { token, body: { message } });
      setText("");
    });
  };

  return (
    <section className="panel chat" aria-label="Party chat">
      <h2>Party chat</h2>
      <small>Players and a human Dungeon Master see this; the AI never does.</small>
      <ul ref={list} aria-live="polite">
        {messages.length === 0 && <li className="subtitle">No messages yet.</li>}
        {messages.map((m) => (
          <li key={m.id} className={m.player_id === playerId ? "mine" : ""}>
            <strong>{m.player_id === playerId ? "You" : m.name}:</strong> {m.text}
          </li>
        ))}
      </ul>
      <form className="row" onSubmit={send}>
        <input
          aria-label="Message to the party" placeholder="Message the party" maxLength={500}
          value={text} onChange={(e) => setText(e.target.value)}
        />
        <button disabled={disabled || busy || !text.trim()}>Send</button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
