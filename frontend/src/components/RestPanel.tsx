import { useState } from "react";
import { api, useRequest, type Character, type RestProposal, type Snapshot } from "../api";
import { DEPARTURES } from "./Encounter";

const WATCHES = ["First watch", "Second watch", "Third watch"];

function activityName(activity: string, kind: RestProposal["kind"], character?: Character) {
  if (activity === "sleep") {
    if (character?.race === "elf") return "Meditate";
    return kind === "long" ? "Sleep" : "Rest";
  }
  return kind === "long" ? WATCHES[Number(activity.slice(-1)) - 1] : "Keep watch";
}

/** The party agrees on a rest and who keeps watch; the night then plays out in the story. */
export function RestPanel({ snapshot, token, character, isHost, disabled }: {
  snapshot: Snapshot;
  token: string;
  character: Character;
  isHost: boolean;
  disabled: boolean;
}) {
  const [activity, setActivity] = useState("sleep");
  // Until the player says otherwise, a hurt character spends what they have: the
  // night stops using dice once HP is full.
  const [chosenDice, setHitDice] = useState<number | null>(null);
  const hitDice = chosenDice
    ?? (character.hp < character.max_hp ? character.hit_dice_remaining : 0);
  const { busy, error, run } = useRequest();
  const base = `/session/${snapshot.session.id}/rest`;
  // A decision about the current fight, or about a trip, is shown in its own panel instead.
  const decision = snapshot.rest;
  const proposal = decision && !DEPARTURES[decision.kind] && decision.kind !== "travel"
    ? decision : null;
  const alive = snapshot.characters.filter((c) => c.status !== "dead");
  const blocked = snapshot.encounter.enemies.some((e) => e.hp > 0)
    ? "Not while enemies are near."
    : alive.some((c) => c.status === "dying") ? "Someone is dying."
      : decision && !proposal ? "The party is deciding something else." : "";
  const off = disabled || busy || character.status === "dead";
  const send = (path: string, method: string, body?: unknown) =>
    run(() => api(base + path, { token, method, body }));

  const options = ["sleep", ...(proposal?.kind === "long" ? [1, 2, 3] : [1]).map((n) => `watch_${n}`)];
  const selected = options.includes(activity) ? activity : "sleep";

  return (
    <section className="panel" aria-label="Rest">
      <h2>Rest</h2>
      {!proposal ? (
        <>
          <div className="row">
            <button className="quiet" disabled={off || Boolean(blocked)} onClick={() => send("", "POST", { type: "short" })}>
              Propose short rest
            </button>
            <button className="quiet" disabled={off || Boolean(blocked)} onClick={() => send("", "POST", { type: "long" })}>
              Propose long rest
            </button>
          </div>
          <small>{blocked || "Time passes, and the night may not be quiet. Set a watch."}</small>
        </>
      ) : (
        <>
          <p>
            A <strong>{proposal.kind} rest</strong> is being planned.
          </p>
          <small>
            {proposal.kind === "long"
              ? "Restores all HP, hit dice and spell slots if nothing interrupts it."
              : "Heals only through hit dice. Warlock slots return; other spell slots need a long rest."}
          </small>
          <ul>
            {alive.map((c) => {
              const plan = proposal.plans[c.id];
              return (
                <li key={c.id}>
                  {c.name}: {plan?.ready ? activityName(plan.activity, proposal.kind, c) : "deciding\u2026"}
                </li>
              );
            })}
          </ul>
          <div className="row">
            <select aria-label="Your night" value={selected} onChange={(e) => setActivity(e.target.value)}>
              {options.map((o) => (
                <option key={o} value={o}>{activityName(o, proposal.kind, character)}</option>
              ))}
            </select>
            <label title="Spent to heal on a short rest, or if a long rest is interrupted">
              Hit dice to heal with ({character.hit_dice_remaining} left)
              <input type="number" min={0} max={character.hit_dice_remaining} value={hitDice}
                onChange={(e) => setHitDice(Number(e.target.value))} />
            </label>
            <button disabled={off} onClick={() => send("/plan", "PUT", {
              activity: selected, hit_dice: hitDice,
            })}>
              {busy ? "Waiting\u2026" : "I\u2019m ready"}
            </button>
          </div>
          <div className="row">
            {isHost && (
              <button className="quiet" disabled={off} onClick={() => send("/start", "POST")} title="Anyone not ready goes to sleep">
                Start now
              </button>
            )}
            {(isHost || proposal.proposed_by === character.id) && (
              <button className="quiet" disabled={off} onClick={() => send("", "DELETE")}>Call it off</button>
            )}
          </div>
        </>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
