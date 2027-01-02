import { useEffect, useRef, useState } from "react";
import { api, useRequest } from "../api";

/** What the server asks one player in the middle of a turn: a reaction, or another roll. */
export interface Question {
  id: string;
  player_id: string;
  character_id: string;
  character: string;
  kind: "reaction" | "inspiration";
  title: string;
  /** What is at stake: "Orc 1 hits Mira: 17 against AC 15". */
  text: string;
  cost: string;
  /** What has just been rolled. */
  log: string[];
  options: { key: string; label: string }[];
  seconds: number;
  left: number;
  /** When the time is up, on this computer's clock. */
  until: number;
}

/** The question itself for whoever decides; for everybody else, whom the game waits for. */
export function Ask({ question, sessionId, token, playerId, isHost }: {
  question: Question;
  sessionId: string;
  token: string;
  playerId: string;
  isHost: boolean;
}) {
  const { busy, error, run } = useRequest();
  const [, tick] = useState(0);
  const panel = useRef<HTMLElement>(null);
  const mine = question.player_id === playerId;

  useEffect(() => {
    const timer = setInterval(() => tick((n) => n + 1), 250);
    return () => clearInterval(timer);
  }, [question.id]);
  // The keyboard goes to the question, but never to a button: an Enter meant for something
  // else must not spend a spell slot. Somebody in the middle of a sentence is left alone.
  useEffect(() => {
    if (!mine) return;
    panel.current?.scrollIntoView?.({ block: "nearest" });
    if (!document.activeElement?.matches("input, textarea")) panel.current?.focus();
  }, [question.id, mine]);

  const answer = (key: string) => run(() => api(`/session/${sessionId}/answer`, {
    token, body: { question_id: question.id, answer: key },
  }));
  const left = Math.max(0, Math.ceil((question.until - Date.now()) / 1000));

  if (!mine) {
    return (
      <p className="panel ask waiting" role="status">
        Waiting for {question.character} to decide: {question.title}{" "}
        {isHost && (
          <button type="button" className="quiet" disabled={busy} onClick={() => answer("no")}>
            Don&rsquo;t wait
          </button>
        )}
        {error && <span className="error" role="alert">{error}</span>}
      </p>
    );
  }
  return (
    <section ref={panel} className="panel ask" tabIndex={-1} aria-label={question.title}>
      <div role="alert">
        <h2>{question.title}?</h2>
        <p>{question.text}</p>
        {question.cost && <p><small>Costs {question.cost}</small></p>}
      </div>
      {question.log.length > 0 && (
        <details>
          <summary>What has happened in this turn</summary>
          <ul className="dice-log">
            {question.log.map((line, index) => <li key={index}>{line}</li>)}
          </ul>
        </details>
      )}
      <div className="row">
        {question.options.map((option) => (
          <button key={option.key} type="button" disabled={busy}
            className={option.key === "no" ? "quiet" : undefined}
            onClick={() => answer(option.key)}>
            {option.label}
          </button>
        ))}
      </div>
      <div className="time-left">
        <meter min={0} max={question.seconds} value={left} aria-label="Time left to decide" />
        <small>{left} s, then the game goes on without it</small>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
