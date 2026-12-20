import { useState, type FormEvent } from "react";
import { api, useRequest } from "../api";

export function DiceRoller({ token, sessionId }: { token: string; sessionId: string }) {
  const [notation, setNotation] = useState("1d20");
  const [history, setHistory] = useState<string[]>([]);
  const { busy, error, run } = useRequest();
  const [shared, setShared] = useState<string | null>(null);

  // The text is the server's own breakdown; chat stays outside the story.
  const share = (line: string) =>
    run(async () => {
      await api(`/session/${sessionId}/chat`, { token, body: { message: `Rolled ${line}` } });
      setShared(line);
    });

  const roll = (value: string) =>
    run(async () => {
      const result = await api<{ breakdown: string }>("/dice/roll", {
        token,
        body: { notation: value },
      });
      setHistory((previous) => [result.breakdown, ...previous].slice(0, 6));
    });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    roll(notation);
  };

  return (
    <section className="panel">
      <h2>Dice</h2>
      <div className="row">
        {[4, 6, 8, 10, 12, 20, 100].map((sides) => (
          <button key={sides} className="quiet" disabled={busy} onClick={() => roll(`1d${sides}`)}>d{sides}</button>
        ))}
      </div>
      <form className="row" onSubmit={submit}>
        <input aria-label="Dice notation" value={notation} maxLength={60} onChange={(e) => setNotation(e.target.value)} />
        <button disabled={busy}>Roll</button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
      <ul className="dice-log">
        {history.map((line, index) => (
          <li key={`${history.length - index}-${line}`}>
            {line}{" "}
            <button type="button" className="quiet" disabled={busy || shared === line}
              aria-label={`Share ${line} with the party`} onClick={() => share(line)}>
              {shared === line ? "Shared" : "Share"}
            </button>
          </li>
        ))}
      </ul>
      <small>Free rolls are not part of the story. Share sends one to the party chat only.</small>
    </section>
  );
}
