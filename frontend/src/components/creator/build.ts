import { ABILITIES, label, spellHint, type Ability, type Rules } from "../../api";
import type { Option } from "./Picker";

/** Everything the player has entered so far. */
export interface Draft {
  name: string;
  race: string;
  subrace: string;
  className: string;
  subclass: string;
  level: number;
  background: string;
  alignment: string;
  gender: string;
  featAbility: string;
  rollSet: number;
  assignment: Record<Ability, number>; // ability -> index in the rolled set
  picks: Partial<Record<Group, string[]>>;
  cart: Record<string, number>;
}

export type Group =
  | "skills" | "languages" | "masteries" | "cantrips" | "spells"
  | "featSkills" | "featCantrips" | "featSpells";

export const GROUPS: Group[] = [
  "skills", "languages", "masteries", "cantrips", "spells",
  "featSkills", "featCantrips", "featSpells",
];

export const EMPTY_DRAFT: Draft = {
  name: "", race: "human", subrace: "", className: "fighter", subclass: "", level: 1,
  background: "soldier", alignment: "neutral_good", gender: "", featAbility: "", rollSet: 0,
  assignment: { str: 0, dex: 1, con: 2, int: 3, wis: 4, cha: 5 }, picks: {}, cart: {},
};

/** What the rules offer for this draft, and which of its picks still count. */
export function buildOf(rules: Rules, draft: Draft) {
  const race = rules.races[draft.race];
  const subraceKey = draft.subrace in race.subraces ? draft.subrace : Object.keys(race.subraces)[0];
  const subrace = race.subraces[subraceKey];
  const cls = rules.classes[draft.className];
  const subclasses = Object.values(rules.subclasses).filter((s) => s.class_name === draft.className);
  const subclass = subclasses.find((s) => s.key === draft.subclass) ?? subclasses[0];
  const background = rules.backgrounds[draft.background];
  const feat = rules.feats[background.feat];
  // Default to the ability the feat's spell list is usually cast with.
  const castingAbility = draft.featAbility || (feat.spell_list === "wizard" ? "int" : "wis");

  const granted = new Set([
    ...race.skills, ...subrace.skills, ...background.skills, ...subclass.skills,
  ]);
  const automatic = [...new Set([...race.languages, ...subrace.languages, ...cls.languages])];
  const highest = cls.max_spell_level[draft.level - 1];
  const spells = Object.values(rules.spells);
  const taught = subclass.taught?.[draft.level - 1] ?? [];
  const classSpells = spells.filter((s) =>
    s.classes.includes(draft.className) && !taught.includes(s.key));
  const spellOption = (s: (typeof spells)[number]): Option => ({
    key: s.key,
    label: s.level ? `${s.name} (level ${s.level})` : s.name,
    hint: spellHint(s),
    title: s.effect,
  });
  const skillOption = (s: string): Option => ({ key: s, label: label(s) });

  type Choice = { title: string; count: number; options: Option[] };
  // Picks that a later change made unavailable are dropped.
  const valid = (group: Group, { options, count }: Choice) =>
    (draft.picks[group] ?? []).filter((k) => options.some((o) => o.key === k)).slice(0, count);

  const own = {
    skills: {
      title: "Class skills", count: cls.skill_count,
      options: cls.skill_options.filter((s) => !granted.has(s)).map(skillOption),
    },
    languages: {
      title: "Extra languages",
      count: race.extra_languages + subrace.extra_languages + background.extra_languages,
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
      title: "Cantrips", count: cls.caster ? cls.cantrips[draft.level - 1] : 0,
      options: classSpells.filter((s) => s.level === 0).map(spellOption),
    },
    spells: {
      title: "Spells", count: cls.caster ? cls.prepared[draft.level - 1] : 0,
      options: classSpells.filter((s) => s.level > 0 && s.level <= highest).map(spellOption),
    },
  };
  // The feat may not repeat a skill or spell the character already has.
  const taken = new Set([
    ...valid("skills", own.skills), ...valid("cantrips", own.cantrips),
    ...valid("spells", own.spells), ...taught,
  ]);
  const featOptions = (level: number) => spells
    .filter((s) => s.classes.includes(feat.spell_list) && s.level === level && !taken.has(s.key))
    .map(spellOption);
  const groups: Record<Group, Choice> = {
    ...own,
    featSkills: {
      title: `${feat.label} skills`, count: feat.skill_picks,
      options: Object.keys(rules.skills).filter((s) => !granted.has(s) && !taken.has(s))
        .map(skillOption),
    },
    featCantrips: { title: `${feat.label} cantrips`, count: feat.cantrips, options: featOptions(0) },
    featSpells: { title: `${feat.label} spell`, count: feat.level_one_spells, options: featOptions(1) },
  };
  const chosen = Object.fromEntries(
    GROUPS.map((g) => [g, valid(g, groups[g])]),
  ) as Record<Group, string[]>;
  const missing = (g: Group) =>
    Math.max(0, Math.min(groups[g].count, groups[g].options.length) - chosen[g].length);

  const usable = (key: string) => {
    const armor = rules.shop[key].properties.armor;
    return !armor || [...cls.armor, ...(subclass.armor ?? [])].includes(String(armor));
  };
  const purchases = Object.entries(draft.cart)
    .filter(([key, quantity]) => quantity > 0 && usable(key))
    .map(([item, quantity]) => ({ item, quantity }));
  const left = rules.budget_cp
    - purchases.reduce((sum, p) => sum + rules.shop[p.item].cost_cp * p.quantity, 0);

  return {
    race, subrace, subraceKey, cls, subclasses, subclass, background, feat, castingAbility,
    granted, automatic, groups, chosen, missing, usable, purchases, left,
  };
}

export type Build = ReturnType<typeof buildOf>;

/** The request that creates (or previews) the character. */
export function bodyOf(draft: Draft, build: Build) {
  const { chosen } = build;
  return {
    name: draft.name.trim(), level: draft.level, alignment: draft.alignment, gender: draft.gender,
    assignment: draft.assignment, purchases: build.purchases,
    race: draft.race, subrace: build.subraceKey, class_name: draft.className,
    subclass: build.subclass.key, background: draft.background, roll_set: draft.rollSet,
    skills: chosen.skills, languages: chosen.languages, masteries: chosen.masteries,
    spells: [...chosen.cantrips, ...chosen.spells],
    feat_skills: chosen.featSkills, feat_spells: [...chosen.featCantrips, ...chosen.featSpells],
    feat_ability: build.feat.spell_list ? build.castingAbility : "",
  };
}

/** The best roll goes to the ability the class needs most, and so on down. */
export function suggestAssignment(order: Ability[], scores: number[]): Record<Ability, number> {
  const best = scores.map((_, i) => i).sort((a, b) => scores[b] - scores[a] || a - b);
  return Object.fromEntries(
    ABILITIES.map((a) => [a, best[order.indexOf(a)]]),
  ) as Record<Ability, number>;
}

/** The class's suggested picks where they are allowed, then whatever is available. */
export function suggestPicks(rules: Rules, draft: Draft): Draft["picks"] {
  const preset = rules.classes[draft.className].preset;
  if (!preset) return draft.picks;
  const wanted: Record<Group, string[]> = {
    skills: preset.skills, languages: [], masteries: preset.masteries,
    cantrips: preset.cantrips, spells: preset.spells,
    featSkills: preset.skills, featCantrips: preset.cantrips, featSpells: preset.spells,
  };
  let picks: Draft["picks"] = {};
  // In order, because what a feat offers depends on the picks before it.
  for (const group of GROUPS) {
    const { options, count } = buildOf(rules, { ...draft, picks }).groups[group];
    const keys = options.map((o) => o.key);
    const first = wanted[group].filter((k) => keys.includes(k));
    picks = { ...picks, [group]: [...first, ...keys.filter((k) => !first.includes(k))].slice(0, count) };
  }
  return picks;
}

/** The suggested gear the class can use, as far as the money goes. */
export function suggestCart(rules: Rules, draft: Draft): Record<string, number> {
  const { usable } = buildOf(rules, draft);
  let left = rules.budget_cp;
  const cart: Record<string, number> = {};
  for (const [key, quantity] of Object.entries(rules.classes[draft.className].preset?.gear ?? {})) {
    const cost = (rules.shop[key]?.cost_cp ?? Infinity) * quantity;
    if (cost > left || !usable(key)) continue;
    cart[key] = quantity;
    left -= cost;
  }
  return cart;
}
