import type { Snapshot } from "../api";

/** 12 345 becomes "12.3k"; small numbers stay exact. */
export function compact(value: number): string {
  if (value < 1000) return String(value);
  if (value < 1_000_000) return `${(value / 1000).toFixed(value < 10_000 ? 1 : 0).replace(/\.0$/, "")}k`;
  return `${(value / 1_000_000).toFixed(1).replace(/\.0$/, "")}M`;
}

/** For the host: what the Dungeon Master model has used, so a setting's cost is visible. */
export function TokenMeter({ snapshot }: { snapshot: Snapshot }) {
  const usage = snapshot.usage;
  if (!usage || usage.turns === 0) return null;
  const last = [...snapshot.turns].reverse().find((t) => (t.input_tokens ?? 0) > 0);
  const share = usage.input ? Math.round((usage.cached / usage.input) * 100) : 0;
  return (
    <span
      className="model"
      title={`Input ${usage.input.toLocaleString()}, output ${usage.output.toLocaleString()}, `
        + `read from the prompt cache ${usage.cached.toLocaleString()} (${share}%), over ${usage.turns} turns`}
    >
      Tokens: {compact(usage.input)} in / {compact(usage.output)} out
      {share > 0 && <> ({share}% cached)</>}
      {last && <> · last turn {compact(last.input_tokens ?? 0)} / {compact(last.output_tokens ?? 0)}</>}
    </span>
  );
}
