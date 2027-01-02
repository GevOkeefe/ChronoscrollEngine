import { activeTurnId, api, label, useRequest, type Snapshot } from "../api";
import { useConfirm } from "./Confirm";
import { SpellTags } from "./SpellTags";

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
          const enchanted = (snapshot.spells ?? []).some(
            (s) => character && s.targets.includes(character.id));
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
                  {(character.conditions.length > 0 || character.status !== "ok" || enchanted
                    || character.flying || character.heroic_inspiration) && (
                    <span className="chips">
                      {character.status !== "ok" && (
                        <span className="chip bad">{label(character.status)}</span>
                      )}
                      {character.conditions.map((c) => (
                        <span key={c} className="chip bad">{label(c)}</span>
                      ))}
                      {character.heroic_inspiration && (
                        <span className="chip good"
                          title="Heroic Inspiration: one failed d20 can be rolled again">
                          Inspired
                        </span>
                      )}
                      {character.flying && (
                        <span className="chip"
                          title="Creatures that can neither fly nor shoot attack at a disadvantage. Striking hand to hand brings the flyer down until their next turn">
                          In the air
                        </span>
                      )}
                      <SpellTags spells={snapshot.spells} id={character.id} />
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
