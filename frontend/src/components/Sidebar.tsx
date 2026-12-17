import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  activeTurnId, api, label, useRequest,
  type Character, type ProviderInfo, type RestProposal, type Snapshot,
} from "../api";
import { useConfirm } from "./Confirm";

export function Party({ snapshot, online, token, isHost, disabled }: {
  snapshot: Snapshot;
  online: string[];
  token: string;
  isHost: boolean;
  disabled: boolean;
}) {
  const { busy, error, run } = useRequest();
  const { confirm, dialog } = useConfirm();
  const turnOf = activeTurnId(snapshot);
  const remove = async (playerId: string, name: string) => {
    const question =
      `Remove ${name} from the game? Their character leaves the party ` +
      "and the join code changes.";
    if (!(await confirm(question, "Remove"))) return;
    run(() =>
      api(`/session/${snapshot.session.id}/players/${playerId}`, { token, method: "DELETE" }),
    );
  };
  return (
    <section className="panel">
      <h2>Party</h2>
      <ul className="party">
        {snapshot.players.map((player) => {
          const character = snapshot.characters.find((c) => c.player_id === player.id);
          const here = online.includes(player.id);
          return (
            <li key={player.id}>
              <span className={here ? "dot online" : "dot"} title={here ? "Online" : "Offline"} />
              <strong>{player.display_name}</strong>
              {player.is_host && " (host)"}
              <br />
              {character
                ? `${character.name}, ${character.class_label} ${character.level}: ${character.hp}/${character.max_hp} HP`
                : "Creating a character"}
              {character && (
                <>
                  {turnOf === character.id && <span className="tag action"> turn</span>}
                  <meter min={0} max={character.max_hp} value={character.hp}
                    low={character.max_hp / 4} high={character.max_hp / 2} optimum={character.max_hp}
                    aria-label={`${character.name} hit points`} />
                  {(character.conditions.length > 0 || character.status !== "ok") && (
                    <span className="chips">
                      {character.status !== "ok" && (
                        <span className="chip bad">{label(character.status)}</span>
                      )}
                      {character.conditions.map((c) => (
                        <span key={c} className="chip bad">{label(c)}</span>
                      ))}
                    </span>
                  )}
                </>
              )}
              {isHost && !player.is_host && (
                <>
                  <br />
                  <button
                    className="quiet"
                    disabled={disabled || busy}
                    aria-label={`Remove ${player.display_name}`}
                    onClick={() => remove(player.id, player.display_name)}
                  >
                    Remove
                  </button>
                </>
              )}
            </li>
          );
        })}
      </ul>
      {error && <p className="error" role="alert">{error}</p>}
      {dialog}
    </section>
  );
}

const APPROACHES: [string, string][] = [
  ["persuasion", "Persuade"],
  ["intimidation", "Intimidate"],
  ["deception", "Deceive"],
  ["animal_handling", "Calm the beasts"],
];

const DEPARTURES: Partial<Record<RestProposal["kind"], string>> = {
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
  const { order = [], round } = snapshot.encounter;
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

export function DiceRoller({ token }: { token: string }) {
  const [notation, setNotation] = useState("1d20");
  const [history, setHistory] = useState<string[]>([]);
  const { busy, error, run } = useRequest();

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
        {history.map((line, index) => <li key={`${history.length - index}-${line}`}>{line}</li>)}
      </ul>
      <small>Free rolls are not part of the story.</small>
    </section>
  );
}

/** Lets the host change the DM's provider and model at any point in the game. */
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

export function ModelPicker({ snapshot, token, isHost }: {
  snapshot: Snapshot;
  token: string;
  isHost: boolean;
}) {
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const { busy, error, run } = useRequest();
  const { id: sessionId, provider_id, model_id } = snapshot.session;
  const current = JSON.stringify([provider_id, model_id]);

  const refresh = useCallback(
    () =>
      run(async () =>
        setProviders((await api<{ providers: ProviderInfo[] }>("/models", { token })).providers),
      ),
    [run, token],
  );
  useEffect(() => {
    if (isHost) refresh();
  }, [isHost, refresh]);

  if (!isHost) return <span className="model">DM model: {model_id}</span>;

  const choose = (value: string) => {
    const [provider, model] = JSON.parse(value) as [string, string];
    run(() =>
      api(`/session/${sessionId}/model`, {
        token,
        method: "PATCH",
        body: { provider_id: provider, model_id: model },
      }),
    );
  };
  const listed = providers.some(
    (p) => p.id === provider_id && p.models.some((m) => m.id === model_id),
  );

  return (
    <span className="model">
      <label>
        DM model{" "}
        <select value={current} disabled={busy} onChange={(e) => choose(e.target.value)}>
          {!listed && <option value={current}>{model_id} ({provider_id})</option>}
          {providers.map((provider) => (
            <optgroup key={provider.id} label={provider.label}>
              {provider.available ? (
                provider.models.map((model) => (
                  <option key={model.id} value={JSON.stringify([provider.id, model.id])}>
                    {model.label}
                  </option>
                ))
              ) : (
                <option disabled value={provider.id}>{provider.error ?? "Unavailable"}</option>
              )}
            </optgroup>
          ))}
        </select>
      </label>
      <button className="quiet" disabled={busy} onClick={refresh} title="Reload model list">&#8635;</button>
      {error && <span className="error" role="alert">{error}</span>}
    </span>
  );
}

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
  // A decision about the current fight is shown in the encounter panel instead.
  const proposal = snapshot.rest && !DEPARTURES[snapshot.rest.kind] ? snapshot.rest : null;
  const alive = snapshot.characters.filter((c) => c.status !== "dead");
  const blocked = snapshot.encounter.enemies.some((e) => e.hp > 0)
    ? "Not while enemies are near."
    : alive.some((c) => c.status === "dying") ? "Someone is dying." : "";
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
