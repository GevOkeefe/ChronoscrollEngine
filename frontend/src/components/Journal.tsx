import { api, useRequest, type JournalKind, type Snapshot } from "../api";
import { useConfirm } from "./Confirm";

const KINDS: [JournalKind, string][] = [
  ["people", "People"], ["places", "Places"], ["quests", "Quests"],
];

/** The campaign so far, as the server keeps it. The host may prune it; nobody writes in it. */
export function Journal({ snapshot, token, isHost, disabled }: {
  snapshot: Snapshot;
  token: string;
  isHost: boolean;
  disabled: boolean;
}) {
  const { busy, error, run } = useRequest();
  const { confirm, dialog } = useConfirm();
  const { journal } = snapshot;
  if (!journal) return null;
  const on = snapshot.session.journal_on !== false;
  const url = `/session/${snapshot.session.id}/journal`;
  const written = journal.summary || KINDS.some(([kind]) => journal[kind].length > 0);

  const remove = async (kind: JournalKind | "summary", name = "") => {
    const question = kind === "summary"
      ? "Clear the summary? A new one is written after some more turns."
      : `Remove ${name} from the journal? The Dungeon Master is no longer reminded of it, and it does not come back.`;
    if (!(await confirm(question, kind === "summary" ? "Clear" : "Remove"))) return;
    run(() => api(`${url}/${kind}${name && `?name=${encodeURIComponent(name)}`}`, {
      token, method: "DELETE",
    }));
  };
  const removeButton = (kind: JournalKind | "summary", name?: string) => isHost && (
    <button type="button" className="quiet" disabled={busy || disabled}
      aria-label={name ? `Remove ${name} from the journal` : "Clear the journal summary"}
      onClick={() => remove(kind, name)}>
      {name ? "Remove" : "Clear"}
    </button>
  );

  return (
    <section className="panel journal" aria-label="Journal">
      <details open>
        <summary>Journal{!on && " (off)"}</summary>
        {!written && (
          <p className="subtitle">
            {on ? "Nothing written yet. The first entry comes after about five turns." : "The journal is switched off."}
          </p>
        )}
        {journal.summary && <p>{journal.summary} {removeButton("summary")}</p>}
        {KINDS.filter(([kind]) => journal[kind].length > 0).map(([kind, title]) => (
          <div key={kind}>
            <h3>{title}</h3>
            <ul>
              {journal[kind].map((entry) => (
                <li key={entry.name}>
                  <span>
                    <strong>{entry.name}</strong>
                    {entry.done && <small> (done)</small>}
                    {entry.note && `: ${entry.note}`}
                  </span>
                  {removeButton(kind, entry.name)}
                </li>
              ))}
            </ul>
          </div>
        ))}
        {error && <p className="error" role="alert">{error}</p>}
      </details>
      {dialog}
    </section>
  );
}

/** For the host, in the settings: whether the AI keeps and reads a journal. */
export function JournalSwitch({ snapshot, token, disabled }: {
  snapshot: Snapshot;
  token: string;
  disabled: boolean;
}) {
  const { busy, error, run } = useRequest();
  return (
    <>
      <label className="check">
        <input type="checkbox" checked={snapshot.session.journal_on !== false}
          disabled={busy || disabled}
          onChange={(e) => run(() => api(`/session/${snapshot.session.id}/journal`, {
            token, method: "PATCH", body: { on: e.target.checked },
          }))} />
        Keep a journal for the AI
      </label>
      <small>
        It remembers people, places and quests, and keeps track of where the party is. Costs up to
        about 400 tokens a turn, a small model call after each action outside a fight (about 500
        tokens), and a larger one every five turns.
      </small>
      {error && <span className="error" role="alert">{error}</span>}
    </>
  );
}
