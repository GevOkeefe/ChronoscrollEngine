import { api, coins, useRequest, type Character, type Snapshot } from "../api";

/** Search for loot, then take what turned up from the party's shared pile. */
export function LootPanel({ snapshot, token, character, disabled }: {
  snapshot: Snapshot;
  token: string;
  character: Character;
  disabled: boolean;
}) {
  const { busy, error, run } = useRequest();
  const { items, gold_cp: gold, bodies, search_blocked: blocked } = snapshot.loot;
  const off = disabled || busy || character.status !== "ok";
  const danger = snapshot.encounter.enemies.some((e) => e.hp > 0);
  const base = `/session/${snapshot.session.id}/loot`;
  const take = (what: string) => run(() => api(`${base}/take`, { token, body: { what } }));
  const sharers = snapshot.characters.filter((c) => c.status !== "dead").length;

  return (
    <section className="panel" aria-label="Loot">
      <h2>Loot</h2>
      <button
        disabled={off || Boolean(blocked)}
        onClick={() => run(() => api(`${base}/search`, { token, method: "POST" }))}
      >
        {busy ? "Working…" : "Search for loot"}
      </button>
      <small>
        {blocked ?? (bodies.length
          ? `Unsearched: ${bodies.join(", ")}.`
          : "A Perception check to find what is hidden nearby.")}
      </small>
      {(gold > 0 || items.length > 0) && (
        <ul aria-label="Found loot">
          {gold > 0 && (
            <li>
              {coins(gold)}{" "}
              <button className="quiet" disabled={off || danger} onClick={() => take("gold")}>
                Take coins
              </button>{" "}
              {sharers > 1 && (
                <button className="quiet" disabled={off || danger} onClick={() => take("split-gold")}>
                  Split coins
                </button>
              )}
            </li>
          )}
          {items.map((item) => (
            <li key={item.id} title={item.description}>
              {item.quantity} &times; {item.name}{" "}
              {item.works && <small>{item.works} </small>}
              {item.curse && <small className="cursed">Cursed: {item.curse}. </small>}
              <button
                className="quiet"
                aria-label={`Take ${item.name}`}
                disabled={off || danger}
                onClick={() => take(item.id)}
              >
                Take
              </button>
            </li>
          ))}
        </ul>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
