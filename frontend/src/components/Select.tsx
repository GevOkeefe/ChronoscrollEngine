/** A drop-down of [value, text] pairs, with its name shown beside it or only read out. */
export function Select({ name, value, options, onChange, bare = false }: {
  name: string;
  value: string;
  options: [string, string][];
  onChange: (value: string) => void;
  /** Without the visible name, where the choice speaks for itself. */
  bare?: boolean;
}) {
  const select = (
    <select aria-label={name} value={value} onChange={(e) => onChange(e.target.value)}>
      {options.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
    </select>
  );
  return bare ? select : <label>{name}{select}</label>;
}
