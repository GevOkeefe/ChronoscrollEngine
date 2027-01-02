import { useState } from "react";
import {
  api, label, useRequest, type Character, type Companion, type Rules, type Snapshot,
} from "../api";
import { useConfirm } from "./Confirm";
import { Select } from "./Select";

/** The party's familiars, steeds and allies: commands, summoning and (host) new ones. */
export function Companions({ snapshot, rules, token, character, isHost, disabled, onLookUp }: {
  snapshot: Snapshot;
  rules: Rules;
  token: string;
  character: Character;
  isHost: boolean;
  disabled: boolean;
  onLookUp?: (monster: string) => void;
}) {
  const { busy, error, run } = useRequest();
  const { confirm, dialog } = useConfirm();
  const [pick, setPick] = useState<Record<string, string>>({});
  const base = `/session/${snapshot.session.id}/companions`;
  const off = disabled || busy;
  const companions = snapshot.companions ?? [];
  const enemies = snapshot.encounter.enemies.filter((e) => e.hp > 0);
  const seen = enemies.filter((e) => !e.out_of_sight);
  const nameOf = (id: string) => snapshot.characters.find((c) => c.id === id)?.name ?? "?";

  const spells = [...character.spells, ...character.feat_spells]
    .filter((key) => rules.summons?.[key]);
  const chosen = (key: string, options: string[]) =>
    options.includes(pick[key]) ? pick[key] : (options[0] ?? "");
  const spell = chosen("spell", spells);
  const summon = rules.summons?.[spell];
  const forms = [
    ...(summon?.forms ?? []),
    ...(character.features?.boon?.includes("chain") ? summon?.pact_forms ?? [] : []),
  ];
  const form = chosen("form", forms.map((f) => f.key));
  const owner = chosen("owner", snapshot.characters.map((c) => c.id));
  const creature = chosen("creature", (rules.allies ?? []).map((a) => a.key));

  const select = (key: string, name: string, value: string, options: [string, string][]) => (
    <Select bare name={name} value={value} options={options}
      onChange={(next) => setPick({ ...pick, [key]: next })} />
  );
  const nameField = (key: string) => (
    <input aria-label="Companion name" placeholder="Name (optional)" maxLength={40}
      value={pick[key] ?? ""} onChange={(e) => setPick({ ...pick, [key]: e.target.value })} />
  );

  const order = (c: Companion, value: string) => {
    const [action, target_id = ""] = value.split(":");
    run(() => api(`${base}/${c.id}/command`, {
      token, method: "PUT", body: { action, target_id },
    }));
  };
  const current = (c: Companion) => {
    if (!c.command) return "auto";
    return c.command.target_id ? `${c.command.action}:${c.command.target_id}` : c.command.action;
  };

  if (!companions.length && !spells.length && !isHost) return null;
  return (
    <section className="panel companions" aria-label="Companions">
      <h2>Companions</h2>
      {companions.length === 0 && <p className="subtitle">No companions yet.</p>}
      <ul>
        {companions.map((c) => {
          const mine = c.owner_id === character.id;
          return (
            <li key={c.id}>
              <strong>{c.name}</strong>
              <br />
              <small>
                {c.creature}, {label(c.kind)} of {nameOf(c.owner_id)}
              </small>
              <br />
              AC {c.armor_class} &middot; {c.hp} / {c.max_hp} HP
              <meter min={0} max={c.max_hp} value={c.hp} aria-label={`${c.name} hit points`} />
              <small>{c.attacks.length ? c.attacks.join("; ") : "Cannot attack; can help."}</small>
              {mine && enemies.length > 0 && (
                <select aria-label={`Order for ${c.name}`} value={current(c)} disabled={off}
                  onChange={(e) => order(c, e.target.value)}>
                  <option value="auto">Acts on its own</option>
                  <option value="hold">Hold back</option>
                  {c.can_attack && seen.map((e) => (
                    <option key={`a${e.id}`} value={`attack:${e.id}`}>Attack {e.name}</option>
                  ))}
                  {seen.map((e) => (
                    <option key={`h${e.id}`} value={`help:${e.id}`}>Distract {e.name}</option>
                  ))}
                </select>
              )}
              <div className="row">
                {onLookUp && (
                  <button className="quiet" aria-label={`Stat block of ${c.name}`}
                    onClick={() => onLookUp(c.monster)}>
                    Stat block
                  </button>
                )}
                {(mine || isHost) && (
                  <button className="quiet" aria-label={`Dismiss ${c.name}`} disabled={off}
                    onClick={async () => {
                      if (!(await confirm(`Dismiss ${c.name}?`, "Dismiss"))) return;
                      run(() => api(`${base}/${c.id}`, { token, method: "DELETE" }));
                    }}>
                    Dismiss
                  </button>
                )}
              </div>
            </li>
          );
        })}
      </ul>
      {companions.some((c) => c.owner_id === character.id) && (
        <small>Orders are carried out when your turn ends; without one, they act on their own.</small>
      )}
      {summon && (
        <details>
          <summary>Summon with a spell</summary>
          {select("spell", "Summoning spell", spell,
            spells.map((s) => [s, rules.spells[s]?.name ?? s]))}
          {select("form", "Creature to summon", form, forms.map((f) => [f.key, f.name]))}
          {nameField("summonName")}
          <small>{summon.note}</small>
          <button
            disabled={off || character.status !== "ok" || (enemies.length > 0 && !summon.in_combat)}
            onClick={() => run(() => api(`${base}/summon`, {
              token, body: { spell, form, name: pick.summonName ?? "" },
            }))}>
            {busy ? "Working…" : "Cast"}
          </button>
        </details>
      )}
      {isHost && (
        <details>
          <summary>Add a story companion (host)</summary>
          {select("owner", "Companion's owner", owner,
            snapshot.characters.map((c) => [c.id, c.name]))}
          {select("creature", "Creature", creature,
            (rules.allies ?? []).map((a) => [a.key, a.name]))}
          {nameField("allyName")}
          <button disabled={off || !owner}
            onClick={() => run(() => api(base, {
              token, body: { character_id: owner, creature, name: pick.allyName ?? "" },
            }))}>
            Add companion
          </button>
        </details>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      {dialog}
    </section>
  );
}
