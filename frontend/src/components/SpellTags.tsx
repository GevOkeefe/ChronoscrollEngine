import { label, type ActiveSpell } from "../api";

/** One tag for each spell at work on someone. */
export function SpellTags({ spells = [], id }: { spells?: ActiveSpell[]; id: string }) {
  const mine = spells.filter((s) => s.targets.includes(id));
  // The same spell from two casters counts once.
  const shown = mine.filter((s, i) => mine.findIndex((o) => o.spell === s.spell) === i);
  return shown.map((s) => (
    <span key={s.spell} className={`chip ${s.helps ? "good" : "bad"}`}
      title={`${s.name}: ${s.about}`}>
      {label(s.tag)}{s.left ? ` (${s.left})` : ""}
    </span>
  ));
}
