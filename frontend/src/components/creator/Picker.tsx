export interface Option {
  key: string;
  label: string;
  hint?: string;
  /** Said on hovering, when there is more to say than the hint. */
  title?: string;
}

/** The [value, text] pairs of a table of the rules, for a Select. */
export const labelsOf = (table: Record<string, { label: string }>): [string, string][] =>
  Object.entries(table).map(([key, { label }]) => [key, label]);

/** Choose exactly `count` of the options. */
export function Picker({ title, options, count, selected, onChange }: {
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
          <label key={option.key} title={option.title || option.hint}>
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
