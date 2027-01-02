import { useState, type FormEvent } from "react";
import { api, PLACES, useRequest, type PlaceKind, type Snapshot } from "../api";

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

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
  const { place, session } = snapshot;
  const leads = session.dm_player_id === playerId;
  const mayChange = leads || (isHost && !session.dm_player_id);
  if (!place && !leads) return null;

  const save = (kind: string, name: string) => run(async () => {
    await api(`/session/${session.id}/place`, { token, method: "PATCH", body: { kind, name } });
    setEditing(false);
  });
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    save(String(form.get("kind")), String(form.get("name") ?? "").trim());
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
          </span>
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
          <button disabled={busy || disabled}>Save</button>
          <button type="button" className="quiet" onClick={() => setEditing(false)}>Cancel</button>
        </form>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </div>
  );
}
