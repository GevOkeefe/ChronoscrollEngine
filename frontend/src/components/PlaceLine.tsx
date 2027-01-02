import { useState, type FormEvent } from "react";
import { api, LIGHTS, PLACES, useRequest, type Light, type PlaceKind, type Snapshot } from "../api";

const PARTS = ["dawn", "morning", "midday", "afternoon", "dusk", "night"];
const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** The dark: who lights the way, and who sees nothing without it. */
function Darkness({ snapshot, token, disabled }: { snapshot: Snapshot; token: string; disabled: boolean }) {
  const { busy, error, run } = useRequest();
  const light = snapshot.light;
  if (!light) return null;
  const { bearer, doused, blind } = light;
  const turn = (lit: boolean) => run(() => api(`/session/${snapshot.session.id}/light`, {
    token, method: "PUT", body: { lit },
  }));
  return (
    <>
      <span>
        {!bearer ? "nobody has a light" : doused ? "the light is out" : `${bearer} has a light`}
        {blind.length > 0 && (
          <span title="Disadvantage on attacks, and creatures that see in the dark have advantage">
            {" "}&middot; <strong>{blind.join(", ")}</strong> cannot see
          </span>
        )}
      </span>
      {bearer && (
        <button type="button" className="quiet" disabled={busy || disabled} onClick={() => turn(doused)}
          title={doused ? "Everybody sees again, and is seen"
            : "With a light nobody is taken by surprise by you. Without it, some of you may see nothing"}>
          {doused ? "Light the way" : "Put out the light"}
        </button>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </>
  );
}

/** Where the party is, above the story. The host can correct the kind of place; only a human
 * Dungeon Master gives it a name, since nobody else decides what there is in the world. */
export function PlaceLine({ snapshot, token, playerId, isHost, disabled }: {
  snapshot: Snapshot;
  token: string;
  playerId: string;
  isHost: boolean;
  disabled: boolean;
}) {
  const { busy, error, run } = useRequest();
  const [editing, setEditing] = useState(false);
  const { place, session, clock } = snapshot;
  const leads = session.dm_player_id === playerId;
  const mayChange = leads || (isHost && !session.dm_player_id);
  const now = clock && (
    <span title={`About ${clock.time}. Actions, rests and trips take time; a fight takes none`}>
      Day {clock.day}, {clock.part}
    </span>
  );
  if (!place && !leads) return now ? <div className="place">{now}</div> : null;

  const save = (kind: string, name: string, light: string, time: string) => run(async () => {
    await api(`/session/${session.id}/place`, {
      token, method: "PATCH", body: { kind, name, light, ...(time && { time }) },
    });
    setEditing(false);
  });
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    save(String(form.get("kind")), String(form.get("name") ?? "").trim(), String(form.get("light") ?? ""),
      String(form.get("time") ?? ""));
  };
  const options = (Object.entries(PLACES) as [PlaceKind, string][]).map(([kind, name]) => (
    <option key={kind} value={kind}>{name}</option>
  ));

  return (
    <div className="place" role="group" aria-label="Where the party is">
      {!editing ? (
        <>
          <span>
            {!place ? "No place set" : place.name
              ? <><strong>{capital(place.name)}</strong> &middot; {PLACES[place.kind].toLowerCase()}</>
              : <strong>{PLACES[place.kind]}</strong>}
            {place?.light && <> &middot; {LIGHTS[place.light].toLowerCase()}</>}
          </span>
          {now}
          <Darkness snapshot={snapshot} token={token} disabled={disabled} />
          {mayChange && (
            <button type="button" className="quiet" disabled={disabled} aria-label="Change the place"
              onClick={() => setEditing(true)}>
              Change
            </button>
          )}
        </>
      ) : (
        <form onSubmit={submit}>
          {leads && (
            <input name="name" aria-label="Name of the place" maxLength={40}
              placeholder="The Old Mill" defaultValue={place?.name} />
          )}
          <select name="kind" aria-label="Kind of place" defaultValue={place?.kind}>{options}</select>
          <select name="light" aria-label="Light" defaultValue={place?.light ?? ""}>
            {!place?.light && <option value="">Light unknown</option>}
            {(Object.entries(LIGHTS) as [Light, string][]).map(([key, name]) => (
              <option key={key} value={key}>{name}</option>
            ))}
          </select>
          {clock && (
            <select name="time" aria-label="Time of day" defaultValue=""
              title="The clock moves on to it, never back">
              <option value="">Still {clock.part}</option>
              {PARTS.filter((part) => part !== clock.part).map((part) => (
                <option key={part} value={part}>It is {part} now</option>
              ))}
            </select>
          )}
          <button disabled={busy || disabled}>Save</button>
          <button type="button" className="quiet" onClick={() => setEditing(false)}>Cancel</button>
        </form>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </div>
  );
}
