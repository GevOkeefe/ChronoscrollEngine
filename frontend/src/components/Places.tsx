import { api, PLACES, useRequest, type Character, type KnownPlace, type Snapshot } from "../api";
import { useConfirm } from "./Confirm";
import { MapView } from "./Map";

const sameName = (a: string, b: string) => {
  const key = (name: string) => name.toLowerCase().replace(/^the /, "").trim();
  return key(a) === key(b);
};

/** As long as a trip takes, with a word about the nights on the way. */
const length = (hours: number) =>
  `about ${hours} ${hours === 1 ? "hour" : "hours"}${hours > 8 ? ", camping on the way" : ""}`;

/** The places the party has been to. Travelling to one is a decision of the whole party; a
 * human Dungeon Master simply says that the party is there. */
export function Places({ snapshot, token, playerId, character, isHost, disabled }: {
  snapshot: Snapshot;
  token: string;
  playerId: string;
  /** The player's own; a Dungeon Master may have none. */
  character?: Character;
  isHost: boolean;
  disabled: boolean;
}) {
  const { busy, error, run } = useRequest();
  const { confirm, dialog } = useConfirm();
  const { places = [], roads = [], place, session } = snapshot;
  const proposal = snapshot.rest?.kind === "travel" ? snapshot.rest : null;
  if (places.length === 0 && !proposal) return null;

  const leads = session.dm_player_id === playerId;
  const mayRemove = leads || (isHost && !session.dm_player_id);
  const alive = snapshot.characters.filter((c) => c.status !== "dead");
  const blocked = snapshot.encounter.enemies.some((e) => e.hp > 0)
    ? "Not while enemies are near."
    : alive.some((c) => c.status === "dying") ? "Someone is dying."
      : snapshot.rest && !proposal ? "The party is deciding something else." : "";
  const off = disabled || busy;
  const mute = off || !character || character.status === "dead";
  const base = `/session/${session.id}`;
  const send = (path: string, method: string, body?: unknown) =>
    run(() => api(base + path, { token, method, body }));

  const remove = async (name: string) => {
    const question = `Take ${name} off the list? It comes back if the party goes there again.`;
    if (await confirm(question, "Remove")) {
      send(`/places?name=${encodeURIComponent(name)}`, "DELETE");
    }
  };

  const isHere = (name: string) => Boolean(place?.name) && sameName(place!.name, name);
  // Worn and charged, it takes everybody anywhere at once.
  const helm = character?.items?.find(
    (i) => i.name === "Helm of Teleportation" && i.worn && (i.charges?.left ?? 0) > 0);
  const choices = ({ name, kind }: KnownPlace, done?: () => void) => {
    const go = (body: object) => {
      done?.();
      send("/rest", "POST", { type: "travel", place: name, ...body });
    };
    if (isHere(name)) return <small>you are here</small>;
    if (leads) {
      return (
        <button className="quiet" disabled={off} aria-label={`The party is at ${name}`}
          onClick={() => { done?.(); send("/place", "PATCH", { kind, name }); }}>
          Go here
        </button>
      );
    }
    return !session.dm_player_id && character && (
      <>
        <button className="quiet" disabled={mute || Boolean(blocked)} aria-label={`Travel to ${name}`}
          onClick={() => go({})}>
          Travel
        </button>
        {helm && (
          <button className="quiet" disabled={mute || Boolean(blocked)} aria-label={`Teleport to ${name}`}
            title="A charge of your helm takes the whole party there at once" onClick={() => go({ teleport: true })}>
            Teleport
          </button>
        )}
      </>
    );
  };

  return (
    <section className="panel places" aria-label="Known places">
      <h2>Known places</h2>
      {proposal && (
        <>
          <p>
            {proposal.teleport ? "Magic may take the party to " : "The party may travel to "}
            <strong>{proposal.place}</strong>{proposal.hours ? `, ${length(proposal.hours)}` : ""}.
          </p>
          <ul>
            {alive.map((c) => (
              <li key={c.id}>{c.name}: {proposal.plans[c.id]?.ready ? "ready" : "deciding…"}</li>
            ))}
          </ul>
          <div className="row">
            {character && !proposal.plans[character.id]?.ready && (
              <button disabled={mute} onClick={() => send("/rest/plan", "PUT", {})}>
                {busy ? "Waiting…" : "I’m coming"}
              </button>
            )}
            {isHost && (
              <button className="quiet" disabled={off} title="Anyone not ready comes along"
                onClick={() => send("/rest/start", "POST")}>
                Start now
              </button>
            )}
            {(isHost || proposal.proposed_by === character?.id) && (
              <button className="quiet" disabled={off} onClick={() => send("/rest", "DELETE")}>
                Call it off
              </button>
            )}
          </div>
        </>
      )}
      {!proposal && (
        <>
          {places.length > 1 && (
            <MapView places={places} roads={roads} here={place?.name ?? ""} mayCorrect={mayRemove}
              disabled={off} actions={choices}
              onLength={(between, hours) => send("/roads", "PUT", { between, hours })} />
          )}
          <ul>
            {places.map((known) => {
              const { name, kind, hours } = known;
              return (
                <li key={name}>
                  <span><strong>{name}</strong> <small>{PLACES[kind].toLowerCase()}
                    {hours && !isHere(name) ? `, ${hours} h` : ""}</small></span>
                  <span className="row">
                    {choices(known)}
                    {mayRemove && (
                      <button className="quiet" disabled={off} aria-label={`Remove ${name} from the list`}
                        onClick={() => remove(name)}>
                        Remove
                      </button>
                    )}
                  </span>
                </li>
              );
            })}
          </ul>
          {!session.dm_player_id && (
            <small>{blocked || "Everyone has to agree, and the way may not be safe."}</small>
          )}
        </>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      {dialog}
    </section>
  );
}
