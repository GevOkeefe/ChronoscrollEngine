import { useState } from "react";
import { api, useRequest, type Character } from "../api";
import { Picker } from "./creator/Picker";

/** Class features the player still has to choose, one after another. Each is chosen once. */
export function FeatureChoices({ character, token, disabled }: {
  character: Character;
  token: string;
  disabled: boolean;
}) {
  const [picked, setPicked] = useState<string[]>([]);
  const { busy, error, run } = useRequest();
  const choices = character.choices ?? [];
  const choice = choices[0];
  if (!choice) return null;
  const selected = picked.filter((key) => choice.options.some((o) => o.key === key));

  return (
    <details open className="panel feature-choices" aria-label="Choose your features">
      <summary>
        Choose your features{choices.length > 1 && ` (${choices.length} to go)`}
      </summary>
      <p>{choice.about}</p>
      <Picker
        title={choice.label}
        options={choice.options.map((o) => ({ key: o.key, label: o.label, hint: o.text }))}
        count={choice.count}
        single={choice.count === 1}
        selected={selected}
        onChange={setPicked}
      />
      <button
        type="button"
        disabled={disabled || busy || selected.length !== choice.count}
        onClick={() => run(async () => {
          await api("/character/features", {
            token, body: { feature: choice.key, picks: selected },
          });
          setPicked([]);
        })}
      >
        Choose for good
      </button>
      <small>
        {disabled ? " Finish the fight first." : " This cannot be changed later. You can also play on and choose another time."}
      </small>
      {error && <p className="error" role="alert">{error}</p>}
    </details>
  );
}
