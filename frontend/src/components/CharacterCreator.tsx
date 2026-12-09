import { useEffect, useState, type FormEvent } from "react";
import {
  ABILITIES, api, coins, label, signed, useRequest,
  type Ability, type Rules,
} from "../api";
import { Passages } from "./CharacterSheet";

interface Option {
  key: string;
  label: string;
  hint?: string;
}

/** Choose exactly `count` of the options. */
function Picker({ title, options, count, selected, onChange }: {
  title: string;
  options: Option[];
  count: number;
  selected: string[];
  onChange: (next: string[]) => void;
}) {
  const needed = Math.min(count, options.length);
  if (needed === 0) return null;
  return (
    <fieldset className="picker">
      <legend>
        {title}: {selected.length}/{needed}
      </legend>
      {options.map((option) => {
        const checked = selected.includes(option.key);
        return (
          <label key={option.key} title={option.hint}>
            <input
              type="checkbox"
              checked={checked}
              disabled={!checked && selected.length >= needed}
              onChange={() =>
                onChange(checked
                  ? selected.filter((k) => k !== option.key)
                  : [...selected, option.key])
              }
            />
            {option.label}
            {option.hint && <small> {option.hint}</small>}
          </label>
        );
      })}
    </fieldset>
  );
}

function Select({ name, value, options, onChange }: {
  name: string;
  value: string;
  options: Option[];
  onChange: (value: string) => void;
}) {
  return (
    <label>
      {name}
      <select aria-label={name} value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}
      </select>
    </label>
  );
}

const asOptions = (table: Record<string, { label: string }>): Option[] =>
  Object.entries(table).map(([key, value]) => ({ key, label: value.label }));

export function CharacterCreator({ rules, token }: { rules: Rules; token: string }) {
  const [name, setName] = useState("");
  const [raceKey, setRace] = useState("human");
  const [subraceKey, setSubrace] = useState("");
  const [classKey, setClass] = useState("fighter");
  const [subclassKey, setSubclass] = useState("");
  const [level, setLevel] = useState(1);
  const [backgroundKey, setBackground] = useState("soldier");
  const [alignment, setAlignment] = useState("neutral_good");
  const [gender, setGender] = useState("");
  const [featAbility, setFeatAbility] = useState("");
  const [rolls, setRolls] = useState<number[][]>([]);
  const [rollSet, setRollSet] = useState(0);
  const [assignment, setAssignment] = useState<Record<Ability, number>>({
    str: 0, dex: 1, con: 2, int: 3, wis: 4, cha: 5,
  });
  const [picks, setPicks] = useState<Record<string, string[]>>({});
  const [cart, setCart] = useState<Record<string, number>>({});
  const { busy, error, run } = useRequest();

  useEffect(() => {
    run(async () => {
      const { sets } = await api<{ sets: number[][] }>("/character/rolls", { token });
      setRolls(sets);
      setRollSet(Math.max(0, sets.length - 1));
    });
  }, [run, token]);

  const race = rules.races[raceKey];
  const subraceOptions = asOptions(race.subraces);
  const subrace = race.subraces[subraceKey] ?? race.subraces[subraceOptions[0].key];
  const cls = rules.classes[classKey];
  const subclassOptions = Object.values(rules.subclasses).filter((s) => s.class_name === classKey);
  const subclass = subclassOptions.find((s) => s.key === subclassKey) ?? subclassOptions[0];
  const background = rules.backgrounds[backgroundKey];
  const feat = rules.feats[background.feat];
  // Default to the ability the feat's spell list is usually cast with.
  const castingAbility = featAbility || (feat.spell_list === "wizard" ? "int" : "wis");
  const featSpells = Object.values(rules.spells)
    .filter((s) => s.classes.includes(feat.spell_list));

  const granted = new Set([
    ...race.skills, ...subrace.skills, ...background.skills, ...subclass.skills,
  ]);
  const automatic = [...new Set([...race.languages, ...subrace.languages, ...cls.languages])];
  const languageCount =
    race.extra_languages + subrace.extra_languages + background.extra_languages;
  const highest = cls.max_spell_level[level - 1];
  const classSpells = Object.values(rules.spells).filter((s) => s.classes.includes(classKey));
  const spellOption = (s: (typeof classSpells)[number]): Option => ({
    key: s.key,
    label: s.level ? `${s.name} (level ${s.level})` : s.name,
    hint: s.kind === "utility" ? "story effect" : s.kind,
  });

  const groups = {
    skills: {
      title: "Class skills", count: cls.skill_count,
      options: cls.skill_options.filter((s) => !granted.has(s))
        .map((s) => ({ key: s, label: label(s) })),
    },
    languages: {
      title: "Extra languages", count: languageCount,
      options: Object.entries(rules.languages)
        .filter(([k]) => !automatic.includes(k) && !rules.secret_languages.includes(k))
        .map(([key, text]) => ({ key, label: text })),
    },
    masteries: {
      title: "Weapon mastery", count: cls.mastery_count,
      options: cls.weapons.map((key) => {
        const weapon = rules.shop[key];
        const mastery = String(weapon.properties.mastery);
        return { key, label: `${weapon.name}: ${label(mastery)}`, hint: rules.masteries[mastery] };
      }),
    },
    cantrips: {
      title: "Cantrips", count: cls.caster ? cls.cantrips[level - 1] : 0,
      options: classSpells.filter((s) => s.level === 0).map(spellOption),
    },
    spells: {
      title: "Spells", count: cls.caster ? cls.prepared[level - 1] : 0,
      options: classSpells.filter((s) => s.level > 0 && s.level <= highest).map(spellOption),
    },
  };
  // Picks that a later change made unavailable are dropped.
  const valid = (group: string, { options, count }: { options: Option[]; count: number }) =>
    (picks[group] ?? []).filter((k) => options.some((o) => o.key === k)).slice(0, count);
  // The feat may not repeat a skill or spell the character already has.
  const taken = new Set([
    ...valid("skills", groups.skills), ...valid("cantrips", groups.cantrips),
    ...valid("spells", groups.spells), ...subclass.spells,
  ]);
  const featOptions = (level: number) =>
    featSpells.filter((s) => s.level === level && !taken.has(s.key)).map(spellOption);
  const allGroups = {
    ...groups,
    featSkills: {
      title: `${feat.label} skills`, count: feat.skill_picks,
      options: Object.keys(rules.skills).filter((s) => !granted.has(s) && !taken.has(s))
        .map((s) => ({ key: s, label: label(s) })),
    },
    featCantrips: { title: `${feat.label} cantrips`, count: feat.cantrips, options: featOptions(0) },
    featSpells: { title: `${feat.label} spell`, count: feat.level_one_spells, options: featOptions(1) },
  };
  type Group = keyof typeof allGroups;
  const chosen = (group: Group) => valid(group, allGroups[group]);
  const incomplete = (Object.keys(allGroups) as Group[]).filter(
    (g) => chosen(g).length < Math.min(allGroups[g].count, allGroups[g].options.length),
  );
  const picker = (group: Group) => (
    <Picker
      {...allGroups[group]}
      selected={chosen(group)}
      onChange={(next) => setPicks({ ...picks, [group]: next })}
    />
  );

  const trained = (key: string) => {
    const armor = rules.shop[key].properties.armor;
    return !armor || cls.armor.includes(String(armor));
  };
  const purchases = Object.entries(cart)
    .filter(([key, quantity]) => quantity > 0 && trained(key))
    .map(([item, quantity]) => ({ item, quantity }));
  const spent = purchases.reduce((sum, p) => sum + rules.shop[p.item].cost_cp * p.quantity, 0);
  const left = rules.budget_cp - spent;

  const scores = rolls[rollSet];
  const assign = (ability: Ability, index: number) => {
    // Each rolled number is used once, so picking a used one swaps the two.
    const other = ABILITIES.find((a) => assignment[a] === index)!;
    setAssignment({ ...assignment, [other]: assignment[ability], [ability]: index });
  };
  const roll = () =>
    run(async () => {
      const { sets } = await api<{ sets: number[][] }>("/character/rolls", {
        token, method: "POST",
      });
      setRolls(sets);
      setRollSet(sets.length - 1);
    });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    // The new sheet arrives through the session socket.
    run(() =>
      api("/character", {
        token,
        body: {
          name, level, alignment, gender, assignment, purchases,
          race: raceKey, subrace: subrace.key, class_name: classKey, subclass: subclass.key,
          background: backgroundKey, roll_set: rollSet,
          skills: chosen("skills"), languages: chosen("languages"),
          masteries: chosen("masteries"), spells: [...chosen("cantrips"), ...chosen("spells")],
          feat_skills: chosen("featSkills"),
          feat_spells: [...chosen("featCantrips"), ...chosen("featSpells")],
          feat_ability: feat.spell_list ? castingAbility : "",
        },
      }),
    );
  };

  const missing = [
    ...(!name.trim() ? ["a name"] : []),
    ...(!scores ? ["ability scores"] : []),
    ...incomplete.map((g) => allGroups[g].title.toLowerCase()),
    ...(left < 0 ? ["a cheaper shopping list"] : []),
  ];

  return (
    <form className="panel creator" onSubmit={submit}>
      <h2>Create your character</h2>
      <label>
        Character name
        <input required value={name} maxLength={40} onChange={(e) => setName(e.target.value)} />
      </label>

      <div className="choices">
        <Select name="Race" value={raceKey} options={asOptions(rules.races)} onChange={setRace} />
        <Select name="Subrace" value={subrace.key} options={subraceOptions} onChange={setSubrace} />
        <Select name="Class" value={classKey} options={asOptions(rules.classes)} onChange={setClass} />
        <Select name="Subclass" value={subclass.key} options={subclassOptions} onChange={setSubclass} />
        <Select name="Background" value={backgroundKey} options={asOptions(rules.backgrounds)} onChange={setBackground} />
        <Select
          name="Alignment" value={alignment} onChange={setAlignment}
          options={Object.entries(rules.alignments).map(([key, text]) => ({ key, label: text }))}
        />
        <Select
          name="Gender" value={gender} onChange={setGender}
          options={[
            { key: "", label: "Not specified" }, { key: "female", label: "Female" },
            { key: "male", label: "Male" }, { key: "nonbinary", label: "Non-binary" },
          ]}
        />
        <label>
          Level
          <input type="number" min={1} max={rules.max_level} value={level}
            onChange={(e) => setLevel(Math.min(rules.max_level, Math.max(1, Number(e.target.value) || 1)))} />
        </label>
      </div>
      <p className="subtitle">
        {race.trait} {subrace.trait} {cls.summary} {subclass.feature} {background.feature}
      </p>
      <p>
        Hit die d{cls.hit_die}. Speaks {automatic.map((k) => rules.languages[k]).join(", ")}.
        Free skills: {[...granted].map(label).join(", ")}.
      </p>
      <Passages
        title={`About the ${race.label}`}
        notes={[
          ...(rules.race_notes?.[raceKey]
            ? [{ name: "Life and customs", text: rules.race_notes[raceKey] }]
            : []),
          ...(rules.race_traits?.[raceKey] ?? []),
          ...(rules.subrace_traits?.[subrace.key] ?? []),
        ]}
      />
      <Passages
        title={`About the ${cls.label}`}
        notes={[
          ...(rules.class_features?.[classKey] ?? []),
          ...(rules.subclass_features?.[subclass.key] ?? []),
        ]
          .filter((f) => f.level <= level)
          .sort((a, b) => a.level - b.level)
          .map((f) => ({ name: `Level ${f.level}: ${f.name}`, text: f.text }))}
      />
      <Passages
        title="About the alignment"
        notes={rules.alignment_descriptions?.[alignment]
          ? [{ name: rules.alignments[alignment], text: rules.alignment_descriptions[alignment] }]
          : []}
      />

      <fieldset>
        <legend>Ability scores (4d6, lowest die dropped)</legend>
        <div className="row">
          <button type="button" onClick={roll} disabled={busy || rolls.length >= rules.max_roll_sets}>
            Roll dice ({rules.max_roll_sets - rolls.length} left)
          </button>
          {rolls.map((set, index) => (
            <label key={index} className="roll-set">
              <input type="radio" name="roll-set" checked={rollSet === index} onChange={() => setRollSet(index)} />
              {set.join(", ")}
            </label>
          ))}
        </div>
        {scores && (
          <div className="abilities">
            {ABILITIES.map((ability) => {
              const bonus = (race.bonuses[ability] ?? 0) + (subrace.bonuses[ability] ?? 0);
              const total = Math.min(20, scores[assignment[ability]] + bonus);
              return (
                <label key={ability}>
                  {ability.toUpperCase()}
                  <select aria-label={`${ability.toUpperCase()} roll`} value={assignment[ability]} onChange={(e) => assign(ability, Number(e.target.value))}>
                    {scores.map((value, index) => <option key={index} value={index}>{value}</option>)}
                  </select>
                  <small>
                    {bonus > 0 && `${signed(bonus)} racial = `}{total} ({signed(Math.floor((total - 10) / 2))})
                  </small>
                </label>
              );
            })}
          </div>
        )}
      </fieldset>

      {picker("skills")}
      {picker("languages")}
      {picker("masteries")}
      {picker("cantrips")}
      {picker("spells")}

      <fieldset>
        <legend>Background feat: {feat.label}</legend>
        <p>{feat.description}</p>
        {feat.spell_list && (
          <Select
            name="Feat spellcasting ability" value={castingAbility} onChange={setFeatAbility}
            options={rules.feat_abilities.map((a) => ({ key: a, label: a.toUpperCase() }))}
          />
        )}
        {picker("featSkills")}
        {picker("featCantrips")}
        {picker("featSpells")}
      </fieldset>

      <fieldset>
        <legend>
          Starting equipment: {coins(left)} left of {coins(rules.budget_cp)} (unspent money is yours)
        </legend>
        <ul className="shop">
          {Object.values(rules.shop).filter((i) => trained(i.key) && i.cost_cp <= rules.budget_cp).map((item) => {
            const quantity = cart[item.key] ?? 0;
            const damage = item.properties.damage;
            return (
              <li key={item.key}>
                <span>
                  {item.name} <small>{coins(item.cost_cp)}{damage ? `, ${damage}` : ""}</small>
                </span>
                <button type="button" className="quiet" aria-label={`Return ${item.name}`} disabled={quantity === 0}
                  onClick={() => setCart({ ...cart, [item.key]: quantity - 1 })}>&minus;</button>
                <span>{quantity}</span>
                <button type="button" className="quiet" aria-label={`Buy ${item.name}`} disabled={item.cost_cp > left}
                  onClick={() => setCart({ ...cart, [item.key]: quantity + 1 })}>+</button>
              </li>
            );
          })}
        </ul>
      </fieldset>

      {error && <p className="error" role="alert">{error}</p>}
      {missing.length > 0 && <p className="notice">Still needed: {missing.join(", ")}.</p>}
      <button disabled={busy || missing.length > 0}>Enter the adventure</button>
    </form>
  );
}
