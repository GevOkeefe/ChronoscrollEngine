import { label, type Rules } from "../../api";
import { Passages } from "../CharacterSheet";
import type { Build, Draft } from "./build";
import { asOptions, Select } from "./Picker";

export function IdentityStep({ rules, draft, build, update }: {
  rules: Rules;
  draft: Draft;
  build: Build;
  update: (change: Partial<Draft>) => void;
}) {
  const { race, subrace, cls, subclass, background } = build;
  return (
    <>
      <label>
        Character name
        <input value={draft.name} maxLength={40} onChange={(e) => update({ name: e.target.value })} />
      </label>
      <div className="choices">
        <Select name="Race" value={draft.race} options={asOptions(rules.races)}
          onChange={(value) => update({ race: value })} />
        <Select name="Subrace" value={build.subraceKey} options={asOptions(race.subraces)}
          onChange={(value) => update({ subrace: value })} />
        <Select name="Class" value={draft.className} options={asOptions(rules.classes)}
          onChange={(value) => update({ className: value })} />
        <Select name="Subclass" value={subclass.key} options={build.subclasses}
          onChange={(value) => update({ subclass: value })} />
        <Select name="Background" value={draft.background} options={asOptions(rules.backgrounds)}
          onChange={(value) => update({ background: value })} />
        <Select name="Alignment" value={draft.alignment}
          options={Object.entries(rules.alignments).map(([key, text]) => ({ key, label: text }))}
          onChange={(value) => update({ alignment: value })} />
        <Select name="Gender" value={draft.gender}
          options={[
            { key: "", label: "Not specified" }, { key: "female", label: "Female" },
            { key: "male", label: "Male" }, { key: "nonbinary", label: "Non-binary" },
          ]}
          onChange={(value) => update({ gender: value })} />
        <label>
          Level
          <input type="number" min={1} max={rules.max_level} value={draft.level}
            onChange={(e) => update({
              level: Math.min(rules.max_level, Math.max(1, Math.floor(Number(e.target.value)) || 1)),
            })} />
        </label>
      </div>
      <p className="subtitle">
        {race.trait} {subrace.trait} {cls.summary} {subclass.feature} {background.feature}
      </p>
      <p>
        Hit die d{cls.hit_die}. Speaks {build.automatic.map((k) => rules.languages[k]).join(", ")}.
        Free skills: {[...build.granted].map(label).join(", ")}.
      </p>
      <Passages
        title={`About the ${race.label}`}
        notes={[
          ...(rules.race_notes?.[draft.race]
            ? [{ name: "Life and customs", text: rules.race_notes[draft.race] }]
            : []),
          ...(rules.race_traits?.[draft.race] ?? []),
          ...(rules.subrace_traits?.[build.subraceKey] ?? []),
        ]}
      />
      <Passages
        title={`About the ${cls.label}`}
        notes={[
          ...(rules.class_features?.[draft.className] ?? []),
          ...(rules.subclass_features?.[subclass.key] ?? []),
        ]
          .filter((f) => f.level <= draft.level)
          .sort((a, b) => a.level - b.level)
          .map((f) => ({ name: `Level ${f.level}: ${f.name}`, text: f.text }))}
      />
      <Passages
        title="About the alignment"
        notes={rules.alignment_descriptions?.[draft.alignment]
          ? [{ name: rules.alignments[draft.alignment], text: rules.alignment_descriptions[draft.alignment] }]
          : []}
      />
    </>
  );
}
