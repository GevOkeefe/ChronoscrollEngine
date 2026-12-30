import type { Rules } from "../../api";
import type { Build, Draft, Group } from "./build";
import { Select } from "../Select";
import { Picker } from "./Picker";

export function ChoicesStep({ rules, draft, build, update }: {
  rules: Rules;
  draft: Draft;
  build: Build;
  update: (change: Partial<Draft>) => void;
}) {
  const { feat } = build;
  const picker = (group: Group) => (
    <Picker
      key={group}
      {...build.groups[group]}
      selected={build.chosen[group]}
      onChange={(next) => update({ picks: { ...draft.picks, [group]: next } })}
    />
  );
  return (
    <>
      {(["skills", "languages", "masteries", "cantrips", "spells"] as const).map(picker)}
      <fieldset>
        <legend>Background feat: {feat.label}</legend>
        <p>{feat.description}</p>
        {feat.spell_list && (
          <Select
            name="Feat spellcasting ability" value={build.castingAbility}
            options={rules.feat_abilities.map((a) => [a, a.toUpperCase()])}
            onChange={(value) => update({ featAbility: value })}
          />
        )}
        {(["featSkills", "featCantrips", "featSpells"] as const).map(picker)}
      </fieldset>
    </>
  );
}
