import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, coins, useRequest, type Rules } from "../api";
import { AbilitiesStep } from "./creator/AbilitiesStep";
import {
  EMPTY_DRAFT, GROUPS, bodyOf, buildOf, suggestAssignment, suggestCart, suggestPicks,
  type Draft,
} from "./creator/build";
import { ChoicesStep } from "./creator/ChoicesStep";
import { IdentityStep } from "./creator/IdentityStep";
import { SheetPreview } from "./creator/SheetPreview";
import { ShopStep } from "./creator/ShopStep";

const STEPS = ["Identity", "Abilities", "Choices", "Equipment", "Review"] as const;
type Step = (typeof STEPS)[number];

export function CharacterCreator({ rules, token }: { rules: Rules; token: string }) {
  const [draft, setDraft] = useState<Draft>(EMPTY_DRAFT);
  const [rolls, setRolls] = useState<number[][]>([]);
  const [step, setStep] = useState<Step>("Identity");
  const { busy, error, run } = useRequest();
  const heading = useRef<HTMLHeadingElement>(null);
  const moved = useRef(false);

  const update = (change: Partial<Draft>) => setDraft((d) => ({ ...d, ...change }));

  useEffect(() => {
    run(async () => {
      const { sets } = await api<{ sets: number[][] }>("/character/rolls", { token });
      setRolls(sets);
      setDraft((d) => ({ ...d, rollSet: Math.max(0, sets.length - 1) }));
    });
  }, [run, token]);
  // Start each step from its heading, but leave the page alone when it first opens.
  useEffect(() => {
    if (moved.current) heading.current?.focus();
  }, [step]);

  const go = (next: Step) => {
    moved.current = true;
    setStep(next);
  };
  const roll = () =>
    run(async () => {
      const { sets } = await api<{ sets: number[][] }>("/character/rolls", {
        token, method: "POST",
      });
      setRolls(sets);
      update({ rollSet: sets.length - 1 });
    });

  const build = buildOf(rules, draft);
  const scores = rolls[draft.rollSet];
  const preset = build.cls.preset;
  const toChoose = GROUPS.reduce((sum, g) => sum + build.missing(g), 0);

  const missing: { step: Step; what: string }[] = [
    ...(draft.name.trim() ? [] : [{ step: "Identity" as const, what: "a name" }]),
    ...(scores ? [] : [{ step: "Abilities" as const, what: "ability scores" }]),
    ...GROUPS.filter((g) => build.missing(g) > 0)
      .map((g) => ({ step: "Choices" as const, what: build.groups[g].title.toLowerCase() })),
    ...(build.left < 0 ? [{ step: "Equipment" as const, what: "a cheaper shopping list" }] : []),
  ];
  const status: Record<Step, string> = {
    Identity: draft.name.trim() ? "complete" : "name needed",
    Abilities: scores ? "complete" : "roll needed",
    Choices: toChoose ? `${toChoose} to choose` : "complete",
    Equipment: build.left < 0 ? "over budget" : `${coins(build.left)} left`,
    Review: missing.length ? "not ready" : "ready",
  };

  const position = STEPS.indexOf(step);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (step !== "Review") {
      go(STEPS[position + 1]);
      return;
    }
    if (busy || missing.length > 0) return;
    // The new sheet arrives through the session socket.
    run(() => api("/character", { token, body: bodyOf(draft, build) }));
  };

  const suggest: Partial<Record<Step, () => void>> = preset ? {
    ...(scores && {
      Abilities: () => update({ assignment: suggestAssignment(preset.abilities, scores) }),
    }),
    Choices: () => update({ picks: suggestPicks(rules, draft) }),
    Equipment: () => update({ cart: suggestCart(rules, draft) }),
  } : {};
  const parts = { rules, draft, build, update };

  return (
    <section className="panel creator" aria-label="Create your character">
      <h2>Create your character</h2>
      <ol className="steps">
        {STEPS.map((s) => (
          <li key={s}>
            <button type="button" className="quiet" aria-current={s === step ? "step" : undefined}
              onClick={() => go(s)}>
              {s} <small>{status[s]}</small>
            </button>
          </li>
        ))}
      </ol>

      <form onSubmit={submit}>
        <h3 ref={heading} tabIndex={-1}>
          Step {position + 1} of {STEPS.length}: {step}
        </h3>
        {suggest[step] && (
          <p className="row">
            <button type="button" className="quiet" onClick={suggest[step]}>
              Suggested for a {build.cls.label}
            </button>
            <small>Replaces what is chosen on this step.</small>
          </p>
        )}
        {step === "Identity" && <IdentityStep {...parts} />}
        {step === "Abilities" && <AbilitiesStep {...parts} rolls={rolls} busy={busy} onRoll={roll} />}
        {step === "Choices" && <ChoicesStep {...parts} />}
        {step === "Equipment" && <ShopStep {...parts} />}
        {step === "Review" && (
          <>
            <p>
              <strong>{draft.name.trim() || "Unnamed"}</strong>, level {draft.level}{" "}
              {build.subrace.label} {build.race.label} {build.cls.label} ({build.subclass.label}),{" "}
              {build.background.label}, {rules.alignments[draft.alignment]}.
            </p>
            {missing.length > 0 && (
              <div className="notice">
                Still needed:
                <ul>
                  {missing.map((m) => (
                    <li key={m.what}>
                      <button type="button" className="quiet" onClick={() => go(m.step)}>
                        {m.what} ({m.step})
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        )}
        {error && <p className="error" role="alert">{error}</p>}
        <div className="row step-buttons">
          {position > 0 && (
            <button type="button" className="quiet" onClick={() => go(STEPS[position - 1])}>Back</button>
          )}
          {step === "Review"
            ? <button disabled={busy || missing.length > 0}>Enter the adventure</button>
            : <button>Next: {STEPS[position + 1]}</button>}
        </div>
      </form>
      {/* Outside the form: the sheet has buttons of its own. */}
      {step === "Review" && missing.length === 0 && (
        <SheetPreview rules={rules} token={token} body={JSON.stringify(bodyOf(draft, build))} />
      )}
    </section>
  );
}
