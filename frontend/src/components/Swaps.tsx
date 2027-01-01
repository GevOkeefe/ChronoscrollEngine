import { useState } from "react";
import { api, spellHint, useRequest, type Character, type Rules } from "../api";

type Offer = NonNullable<Character["swaps"]>[number];

/** Giving up one spell, or one invocation, for another: once at each level. */
export function Swaps({ character, rules, token, disabled }: {
  character: Character;
  rules: Rules;
  token: string;
  disabled: boolean;
}) {
  const offers = character.swaps ?? [];
  if (!offers.length) return null;
  return (
    <>
      {offers.map((offer) => (
        <Swap key={`${offer.key}-${character.level}`} offer={offer} rules={rules} token={token}
          disabled={disabled} />
      ))}
    </>
  );
}

function Swap({ offer, rules, token, disabled }: {
  offer: Offer;
  rules: Rules;
  token: string;
  disabled: boolean;
}) {
  const [out, setOut] = useState("");
  const [into, setInto] = useState("");
  const { busy, error, run } = useRequest();
  const what = offer.key === "spell" ? "a spell" : "an invocation";
  const nameOf = (o: Offer["out"][number]) => {
    const spell = rules.spells[o.key];
    return o.label ?? (spell ? `${spell.name} (level ${spell.level})` : o.key);
  };
  const order = (o: Offer["out"][number]) => rules.spells[o.key]?.level ?? 0;
  const sorted = (options: Offer["out"]) => [...options].sort(
    (a, b) => order(a) - order(b) || nameOf(a).localeCompare(nameOf(b)));
  const ready = offer.out.some((o) => o.key === out) && offer.into.some((o) => o.key === into);
  const chosen = offer.into.find((o) => o.key === into);
  const spell = rules.spells[into];
  const about = chosen?.text || (chosen && spell ? spell.effect || spellHint(spell) : "");
  const select = (title: string, value: string, set: (v: string) => void, options: Offer["out"]) => (
    <label>
      {title}
      <select value={value} onChange={(e) => set(e.target.value)}>
        <option value="">Choose…</option>
        {sorted(options).map((o) => <option key={o.key} value={o.key}>{nameOf(o)}</option>)}
      </select>
    </label>
  );

  return (
    <details className="swap">
      <summary>Swap {what}</summary>
      {select("Give up", out, setOut, offer.out)}
      {select("Learn instead", into, setInto, offer.into)}
      {about && <small>{about}</small>}
      <button
        type="button"
        disabled={disabled || busy || !ready}
        onClick={() => run(() => api("/character/swap", {
          token, body: { kind: offer.key, out, into },
        }))}
      >
        Swap
      </button>
      <small>{disabled ? "Finish the fight first." : "Once at each level."}</small>
      {error && <p className="error" role="alert">{error}</p>}
    </details>
  );
}
