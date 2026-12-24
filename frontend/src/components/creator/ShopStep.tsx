import { useState } from "react";
import { coins, label, type Rules } from "../../api";
import type { Build, Draft } from "./build";

export function ShopStep({ rules, draft, build, update }: {
  rules: Rules;
  draft: Draft;
  build: Build;
  update: (change: Partial<Draft>) => void;
}) {
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("");
  const { cart } = draft;
  const { left } = build;
  const wanted = query.trim().toLowerCase();
  const stock = Object.values(rules.shop)
    .filter((i) => build.usable(i.key) && i.cost_cp <= rules.budget_cp);
  const kinds = [...new Set(stock.map((i) => i.item_type))];
  // What is in the cart stays in sight whatever the filter says.
  const shown = stock.filter((i) => (cart[i.key] ?? 0) > 0
    || ((!kind || i.item_type === kind) && i.name.toLowerCase().includes(wanted)));
  const change = (key: string, quantity: number) => update({ cart: { ...cart, [key]: quantity } });
  return (
    <fieldset>
      <legend>
        Starting equipment: {coins(left)} left of {coins(rules.budget_cp)} (unspent money is yours)
      </legend>
      <p>
        In your pack: {build.purchases.length
          ? build.purchases.map((p) => rules.shop[p.item].name + (p.quantity > 1 ? ` × ${p.quantity}` : "")).join(", ")
          : "nothing yet"}.
      </p>
      <div className="row">
        <label>
          Search the shop
          <input type="search" value={query} maxLength={40}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") e.preventDefault(); }} />
        </label>
        <label>
          Show
          <select value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">Everything</option>
            {kinds.map((k) => <option key={k} value={k}>{label(k)}</option>)}
          </select>
        </label>
      </div>
      {shown.length === 0 && <p className="subtitle">Nothing in the shop matches.</p>}
      <ul className="shop" aria-label="Shop">
        {shown.map((item) => {
          const quantity = cart[item.key] ?? 0;
          const damage = item.properties.damage;
          return (
            <li key={item.key}>
              <span>
                {item.name} <small>{coins(item.cost_cp)}{damage ? `, ${damage}` : ""}</small>
              </span>
              <button type="button" className="quiet" aria-label={`Return ${item.name}`}
                disabled={quantity === 0} onClick={() => change(item.key, quantity - 1)}>&minus;</button>
              <span>{quantity}</span>
              <button type="button" className="quiet" aria-label={`Buy ${item.name}`}
                disabled={item.cost_cp > left} onClick={() => change(item.key, quantity + 1)}>+</button>
            </li>
          );
        })}
      </ul>
    </fieldset>
  );
}
