export interface Option {
  key: string;
  label: string;
  hint?: string;
}

export const asOptions = (table: Record<string, { label: string }>): Option[] =>
  Object.entries(table).map(([key, value]) => ({ key, label: value.label }));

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

export function Select({ name, value, options, onChange }: {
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
