import { coins, label, type Character, type Item, type Rules } from "../api";
import type { Shortcut } from "./Adventure";
import { About } from "./About";

/** Where things are worn, in the order they are listed. "held" is magic that must be attuned. */
export const PLACES: [string, string][] = [
  ["armor", "Armor"], ["shield", "Shield"], ["clothes", "Clothes"], ["cloak", "Cloak"],
  ["head", "Head"], ["eyes", "Eyes"], ["neck", "Neck"], ["hands", "Hands"],
  ["wrists", "Wrists"], ["waist", "Waist"], ["feet", "Feet"], ["ring", "Ring"], ["held", "Held"],
];

/** Things the action "Use an item" can do something with right now. */
export function usable(items: Item[]): Item[] {
  const found = items.filter((i) => i.item_type === "potion" || (i.scroll && !i.cannot_read) || (
    i.charges && i.charges.left > 0 && (i.charges.casts.length > 0 || !(i.charges.on_hit || i.charges.by_itself))
    && (!i.place || i.worn)
  ));
  return found.filter((i, at) => found.findIndex((other) => other.name === i.name) === at);
}

interface Props {
  character: Character;
  rules: Rules;
  /** In a fight only a shield can change, for an action. */
  fighting?: boolean;
  /** Asks first, then throws it away. */
  onDrop?: (itemId: string, name: string, quantity: number) => void;
  onWear?: (itemId: string, worn: boolean) => void;
  /** Asks first, then copies a scroll into the spellbook. */
  onCopy?: (item: Item) => void;
  onShortcut?: (shortcut: Omit<Shortcut, "n">) => void;
}

/** What is worn, and below it what is only carried. */
export function Bag({ character: c, rules, fighting, onDrop, onWear, onCopy, onShortcut }: Props) {
  const worn = PLACES.flatMap(([place, name]) =>
    c.items.filter((i) => i.worn && i.place === place).map((item) => ({ item, name })));
  const ready = new Set(usable(c.items).map((i) => i.name));

  const wearButton = (item: Item) => {
    if (!onWear || !item.place || item.cannot_wear) return null;
    if (fighting && item.place !== "shield") return null;
    const held = item.place === "held";
    const words = item.worn ? (held ? "Let go" : "Take off") : (held ? "Attune" : "Put on");
    return (
      <button className="quiet drop" aria-label={`${words}: ${item.name}`}
        title={fighting ? "This takes your action" : undefined}
        onClick={() => onWear(item.id, !item.worn)}>
        {words}
      </button>
    );
  };

  const row = (item: Item, place?: string) => {
    const mastery = c.masteries.includes(String(item.properties.weapon))
      ? String(item.properties.mastery)
      : "";
    const ordinary = !item.charges && !item.scroll && item.item_type === "gear";
    return (
      <li key={item.id}>
        <span>
          {place && <small>{place}: </small>}
          {item.name}{!item.worn && <> &times; {item.quantity}</>}
          {item.properties.damage && <small> {item.properties.damage}</small>}
          {mastery && (
            <small className="proficient" title={rules.masteries[mastery]}>
              {" "}{label(mastery)}
            </small>
          )}
          {item.charges && (
            <small> {item.charges.left} of {item.charges.max} charges</small>
          )}
          {item.works && <small className="works">{item.works}</small>}
          {item.curse && <small className="works cursed">Cursed: {item.curse}.</small>}
          {!item.worn && item.attunes && !item.cannot_wear && (
            <small className="works">Works only once you attune to it.</small>
          )}
          {item.cannot_read && <small className="works">{item.cannot_read}.</small>}
          {item.cannot_wear && <small className="works">{item.cannot_wear}.</small>}
        </span>
        <About name={item.name} text={item.description} />
        {wearButton(item)}
        {onShortcut && (ready.has(item.name) || (ordinary && !item.worn)) && (
          <button className="quiet drop" aria-label={`Use ${item.name}`}
            onClick={() => onShortcut(ready.has(item.name)
              ? { kind: "use_item", choice: { potion: item.name } }
              : { kind: "free", text: `I use my ${item.name}.` })}>
            Use
          </button>
        )}
        {onCopy && item.copy && !fighting && (
          <button className="quiet drop" aria-label={`Copy into spellbook: ${item.name}`}
            onClick={() => onCopy(item)}>
            Copy into spellbook
          </button>
        )}
        {onDrop && !(item.worn && fighting) && (
          <>
            <button className="quiet drop" aria-label={`Throw away one ${item.name}`}
              onClick={() => onDrop(item.id, item.name, 1)}>
              {item.quantity > 1 ? "Drop 1" : "Drop"}
            </button>
            {item.quantity > 1 && (
              <button className="quiet drop" aria-label={`Throw away all ${item.name}`}
                onClick={() => onDrop(item.id, item.name, item.quantity)}>
                All
              </button>
            )}
          </>
        )}
      </li>
    );
  };

  const [attuned, most] = c.attuned ?? [0, 3];
  return (
    <>
      <p className="coins">Money: {coins(c.gold_cp)}</p>
      {worn.length > 0 && (
        <>
          <h3>Worn</h3>
          <ul className="inventory" aria-label="Worn">
            {worn.map(({ item, name }) => row(item, name))}
          </ul>
        </>
      )}
      {(attuned > 0 || c.items.some((i) => i.attunes)) && (
        <p>Attuned to {attuned} of {most} magic items.</p>
      )}
      {fighting && <p><small>In a fight only a shield can be put on or away, as your action.</small></p>}
      {worn.length > 0 && <h3>Carried</h3>}
      <ul className="inventory" aria-label="Carried">
        {c.items.filter((i) => !i.worn).map((item) => row(item))}
      </ul>
    </>
  );
}
