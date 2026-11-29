import { ABILITIES, coins, label, signed, type Character, type Note, type Rules } from "../api";

/** A description from the rules reference, folded away until asked for. */
export function About({ name, text }: { name: string; text?: string }) {
  if (!text) return null;
  return (
    <details className="about">
      <summary aria-label={`About ${name}`}>About</summary>
      <p>{text}</p>
    </details>
  );
}

/** Rulebook passages, each folded away under its name. */
export function Passages({ title, notes }: { title: string; notes: Note[] }) {
  if (!notes.length) return null;
  return (
    <details>
      <summary>{title}</summary>
      {notes.map((note, i) => (
        <details key={i} className="about">
          <summary>{note.name}</summary>
          <p>{note.text}</p>
        </details>
      ))}
      <small>Rulebook text. The game plays out only the traits and features it lists.</small>
    </details>
  );
}

/** The character as the server reports it. Nothing here can be edited: stats and
 * belongings change only through the story. */
export function CharacterSheet({ character: c, rules, onDrop }: {
  character: Character;
  rules: Rules;
  /** Given, each item offers to be thrown away. */
  onDrop?: (itemId: string, quantity: number) => void;
}) {
  const drop = (id: string, name: string, quantity: number) => {
    if (window.confirm(`Throw away ${quantity} × ${name}? It is gone for good.`)) {
      onDrop?.(id, quantity);
    }
  };
  return (
    <section className="panel sheet" aria-label="Character sheet">
      <h2>{c.name}</h2>
      <p>
        Level {c.level} {c.class_label} ({c.subclass_label})
        <br />
        {c.race_label} ({c.subrace_label}) &middot; {c.background_label} &middot; {c.alignment_label}
      </p>
      <meter min={0} max={c.max_hp} low={c.max_hp / 4} high={c.max_hp / 2} optimum={c.max_hp} value={c.hp} />
      <p className="hp" data-testid="hp">
        {c.hp} / {c.max_hp} HP{c.temp_hp > 0 && ` (+${c.temp_hp} temporary)`} &middot; AC{" "}
        {c.armor_class}
      </p>
      {c.status !== "ok" && (
        <p className="error">
          {label(c.status)} &middot; death saves {c.death_successes} passed, {c.death_failures}{" "}
          failed
        </p>
      )}
      {c.conditions.length > 0 && (
        <>
          <p>Conditions: {c.conditions.map(label).join(", ")}</p>
          {c.conditions.map((key) => (
            <About key={key} name={label(key)} text={rules.condition_descriptions?.[key]} />
          ))}
        </>
      )}

      <div className="abilities">
        {ABILITIES.map((ability) => (
          <div key={ability} className="ability" title={rules.ability_descriptions?.[ability]}>
            <span>{ability.toUpperCase()}</span>
            <strong data-testid={`mod-${ability}`}>{signed(c.modifiers[ability])}</strong>
            <span data-testid={`score-${ability}`}>{c.abilities[ability]}</span>
            <small>save {signed(c.saving_throws[ability])}</small>
          </div>
        ))}
      </div>

      <p>
        Proficiency {signed(c.proficiency_bonus)} &middot; Hit dice {c.hit_dice_remaining}/
        {c.level} d{c.hit_die}
      </p>
      <p data-testid="xp">
        Experience: {c.xp}
        {c.next_level_xp ? ` / ${c.next_level_xp} XP for level ${c.level + 1}` : " XP (top level)"}
      </p>
      {c.next_level_xp && (
        <meter min={0} max={c.next_level_xp} value={Math.min(c.xp, c.next_level_xp)} />
      )}
      {Object.keys(c.spell_slots).length > 0 && (
        <p>
          Spell slots:{" "}
          {Object.entries(c.spell_slots)
            .map(([level, p]) => `L${level} ${p.max - p.used}/${p.max}`)
            .join(" \u00b7 ")}
        </p>
      )}
      <p
        title={(c.languages ?? [])
          .map((key, i) => `${c.language_labels[i]}\n${rules.language_descriptions?.[key] ?? ""}`)
          .join("\n\n")}
      >
        Languages: {c.language_labels.join(", ")}
      </p>
      <About name={c.alignment_label} text={rules.alignment_descriptions?.[c.alignment ?? ""]} />
      <p title={c.feat_description}>Feat: {c.feat_label}</p>
      <p><small>{c.feat_description}</small></p>
      {c.feat_spells.length > 0 && (
        <p>
          Feat spells: {c.feat_spells.map((key) => rules.spells[key]?.name ?? key).join(", ")}
          <br />
          <small>Free casting {c.feat_cast_used ? "used until a long rest" : "available"}</small>
        </p>
      )}

      {c.spells.length > 0 && (
        <details>
          <summary>Spells</summary>
          <ul>
            {c.spells.map((key) => {
              const spell = rules.spells[key];
              return (
                <li key={key}>
                  {spell?.name ?? key} <small>{spell?.level ? `level ${spell.level}` : "cantrip"}</small>
                  <About name={spell?.name ?? key} text={spell?.description} />
                </li>
              );
            })}
          </ul>
        </details>
      )}
      <details>
        <summary>Skills</summary>
        <ul className="skills">
          {Object.entries(c.skills).map(([skill, value]) => (
            <li
              key={skill}
              className={c.proficient_skills.includes(skill) ? "proficient" : ""}
              title={rules.skill_descriptions?.[skill]}
            >
              {label(skill)} <span>{signed(value)}</span>
            </li>
          ))}
        </ul>
      </details>
      <details>
        <summary>Traits and features</summary>
        <ul>{c.traits.map((trait) => <li key={trait}>{trait}</li>)}</ul>
      </details>

      <Passages
        title="Race traits (rulebook)"
        notes={[
          ...(rules.race_traits?.[c.race] ?? []),
          ...(rules.subrace_traits?.[c.subrace ?? ""] ?? []),
        ]}
      />
      <Passages
        title="Class features (rulebook)"
        notes={[
          ...(rules.class_features?.[c.class_name] ?? []),
          ...(rules.subclass_features?.[c.subclass ?? ""] ?? []),
        ]
          .filter((f) => f.level <= c.level)
          .sort((a, b) => a.level - b.level)
          .map((f) => ({ name: `Level ${f.level}: ${f.name}`, text: f.text }))}
      />

      <h3>Inventory</h3>
      <p>Money: {coins(c.gold_cp)}</p>
      <ul className="inventory">
        {c.items.map((item) => {
          const mastery = c.masteries.includes(String(item.properties.weapon))
            ? String(item.properties.mastery)
            : "";
          return (
            <li key={item.id}>
              <span>
                {item.name} &times; {item.quantity}
                {item.properties.damage && <small> {item.properties.damage}</small>}
                {mastery && (
                  <small className="proficient" title={rules.masteries[mastery]}> {label(mastery)}</small>
                )}
              </span>
              <About name={item.name} text={item.description} />
              {onDrop && (
                <>
                  <button className="quiet drop" aria-label={`Throw away one ${item.name}`}
                    onClick={() => drop(item.id, item.name, 1)}>
                    {item.quantity > 1 ? "Drop 1" : "Drop"}
                  </button>
                  {item.quantity > 1 && (
                    <button className="quiet drop" aria-label={`Throw away all ${item.name}`}
                      onClick={() => drop(item.id, item.name, item.quantity)}>
                      All
                    </button>
                  )}
                </>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
