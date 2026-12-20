import { api, useRequest, type Snapshot } from "../api";

const CHOICES: [string, string][] = [["short", "Short"], ["normal", "Normal"], ["long", "Long"]];

/** The host's choice of how long the AI's replies are. Shorter replies cost fewer tokens. */
export function ReplyLengthPicker({ snapshot, token, isHost }: {
  snapshot: Snapshot;
  token: string;
  isHost: boolean;
}) {
  const { busy, error, run } = useRequest();
  if (!isHost) return null;
  return (
    <span className="model">
      <label title="Applies from the next turn. Short saves tokens; Long allows fuller scenes.">
        Replies{" "}
        <select
          value={snapshot.session.reply_length ?? "normal"}
          disabled={busy}
          onChange={(e) => run(() => api(`/session/${snapshot.session.id}/reply-length`, {
            token, method: "PATCH", body: { reply_length: e.target.value },
          }))}
        >
          {CHOICES.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
        </select>
      </label>
      {error && <span className="error" role="alert">{error}</span>}
    </span>
  );
}
