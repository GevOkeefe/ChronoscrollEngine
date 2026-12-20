import { useState } from "react";

type Stats = { cr: number; hp: number; ac: number };

const FRACTIONS: Record<number, string> = { 0.125: "1/8", 0.25: "1/4", 0.5: "1/2" };

/** Challenge rating as the rules write it: 1/4 rather than 0.25. */
export function crLabel(cr: number): string {
  return FRACTIONS[cr] ?? String(cr);
}

const SHOWN = 40;

/** Search the creatures by name and pick one, seeing how dangerous and tough each is. */
export function MonsterPicker({ monsters, stats, value, onChange }: {
  monsters: Record<string, string>;
  stats?: Record<string, Stats>;
  value: string;
  onChange: (key: string) => void;
}) {
  const [query, setQuery] = useState("");
  const wanted = query.trim().toLowerCase();
  const matches = Object.entries(monsters)
    .filter(([, name]) => name.toLowerCase().includes(wanted))
    .sort(([a, an], [b, bn]) => (stats?.[a]?.cr ?? 0) - (stats?.[b]?.cr ?? 0) || an.localeCompare(bn))
    .slice(0, SHOWN);
  const describe = (key: string) => {
    const s = stats?.[key];
    return s ? `${monsters[key]} · CR ${crLabel(s.cr)} · ${s.hp} HP · AC ${s.ac}` : monsters[key];
  };
  return (
    <div className="monster-picker">
      <label>
        Find a creature
        <input type="search" value={query} maxLength={40} placeholder="goblin, wolf, ogre…"
          onChange={(e) => setQuery(e.target.value)} />
      </label>
      <label>
        Creature
        <select size={6} value={value} onChange={(e) => onChange(e.target.value)}>
          {matches.map(([key]) => <option key={key} value={key}>{describe(key)}</option>)}
        </select>
      </label>
      {matches.length === 0 && <small>No creature by that name.</small>}
      {value in monsters && <small>Chosen: {describe(value)}</small>}
    </div>
  );
}
