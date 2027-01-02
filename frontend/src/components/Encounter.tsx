import { useState } from "react";
import { activeTurnId, api, useRequest, type Character, type RestProposal, type Snapshot } from "../api";
import { Sight } from "./Sight";

const APPROACHES: [string, string][] = [
  ["persuasion", "Persuade"],
  ["intimidation", "Intimidate"],
  ["deception", "Deceive"],
  ["animal_handling", "Calm the beasts"],
];

export const DEPARTURES: Partial<Record<RestProposal["kind"], string>> = {
  flee: "flee",
  surrender: "surrender",
  negotiate: "negotiate",
};

/** The fight, and the ways out of it. Leaving is a party decision that the dice settle. */
export function Encounter({ snapshot, token, character, isHost, disabled, onLookUp }: {
  snapshot: Snapshot;
  token: string;
  character: Character;
  isHost: boolean;
  disabled: boolean;
  onLookUp?: (monster: string) => void;
}) {
  const { enemies } = snapshot.encounter;
  const [approach, setApproach] = useState("persuasion");
  const { busy, error, run } = useRequest();
  const base = `/session/${snapshot.session.id}/rest`;
  const proposal = snapshot.rest && DEPARTURES[snapshot.rest.kind] ? snapshot.rest : null;
  const off = disabled || busy || character.status === "dead";
  const send = (path: string, method: string, body?: unknown) =>
    run(() => api(base + path, { token, method, body }));
  const propose = (type: string) =>
    send("", "POST", { type, approach: type === "negotiate" ? approach : "" });
  const needed = snapshot.characters.filter((c) => c.hp > 0);
  const turnOf = activeTurnId(snapshot);
  const { order = [], round, surprised = [] } = snapshot.encounter;
  // Only the player whose turn it is may suggest a way out; if everyone is down, anyone may.
  const notMyTurn = Boolean(turnOf) && turnOf !== character.id && needed.length > 0;
  const holder = snapshot.characters.find((c) => c.id === turnOf);
  const combatants = [...snapshot.characters, ...enemies];

  return (
    <section className="panel" aria-label="Encounter">
      <h2>Encounter</h2>
      {enemies.length === 0 ? (
        <p className="subtitle">No enemies in sight.</p>
      ) : (
        <ul className="enemies">
          {enemies.map((enemy) => (
            <li key={enemy.id} className={enemy.hp === 0 ? "defeated" : ""}>
              {enemy.name} (AC {enemy.armor_class}) {enemy.hp}/{enemy.max_hp}
              {enemy.shoots && (
                <small title="Attack it hand to hand, and it has to put its bow away">
                  {" "}shoots from afar
                </small>
              )}
              <Sight enemy={enemy} />
              <meter min={0} max={enemy.max_hp} value={enemy.hp}
                aria-label={`${enemy.name} hit points`} />
              {onLookUp && (
                <button
                  className="quiet"
                  aria-label={`Stat block of ${enemy.name}`}
                  onClick={() => onLookUp(enemy.monster)}
                >
                  Stat block
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {turnOf && (
        <>
          <p>
            Round {round}:{" "}
            <strong>
              {turnOf === character.id
                ? "your turn"
                : `${combatants.find((c) => c.id === turnOf)?.name ?? "…"}’s turn`}
            </strong>
          </p>
          <ol className="initiative" aria-label="Initiative order">
            {order.map((entry) => (
              <li key={entry.id} className={entry.id === turnOf ? "current" : ""}>
                {combatants.find((c) => c.id === entry.id)?.name ?? entry.id} <small>{entry.initiative}</small>
                {round === 1 && surprised.includes(entry.id) && (
                  <small title="Disadvantage on initiative"> surprised</small>
                )}
              </li>
            ))}
          </ol>
          {isHost && holder && holder.id !== character.id && (
            <button className="quiet" disabled={disabled || busy}
              onClick={() => run(() => api(`/session/${snapshot.session.id}/combat/skip`, {
                token, body: { character_id: holder.id },
              }))}>
              Skip {holder.name}&rsquo;s turn
            </button>
          )}
        </>
      )}
      {enemies.some((e) => e.hp > 0) && !proposal && (
        <>
          <div className="row">
            <button className="quiet" disabled={off || notMyTurn} onClick={() => propose("flee")}>Flee</button>
            <button className="quiet" disabled={off || notMyTurn} onClick={() => propose("surrender")}>Surrender</button>
          </div>
          <div className="row">
            <select aria-label="Negotiation approach" value={approach} onChange={(e) => setApproach(e.target.value)}>
              {APPROACHES.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
            </select>
            <button className="quiet" disabled={off || notMyTurn} onClick={() => propose("negotiate")}>Negotiate</button>
          </div>
          <small>The party must agree, and success is not certain.</small>
        </>
      )}
      {proposal && (
        <>
          <p>
            The party is deciding whether to <strong>{DEPARTURES[proposal.kind]}</strong>
            {proposal.approach && ` (${proposal.approach.replace("_", " ")})`}.
          </p>
          <ul>
            {needed.map((c) => (
              <li key={c.id}>{c.name}: {proposal.plans[c.id]?.ready ? "agrees" : "deciding…"}</li>
            ))}
          </ul>
          <div className="row">
            <button disabled={off} onClick={() => send("/plan", "PUT", { activity: "sleep", hit_dice: 0 })}>
              {busy ? "Waiting…" : "Agree"}
            </button>
            {isHost && (
              <button className="quiet" disabled={off} onClick={() => send("/start", "POST")}>Go now</button>
            )}
            {(isHost || proposal.proposed_by === character.id) && (
              <button className="quiet" disabled={off} onClick={() => send("", "DELETE")}>Keep fighting</button>
            )}
          </div>
        </>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
