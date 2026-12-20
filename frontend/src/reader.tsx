import { useEffect, useState } from "react";

const KEY = "chronoscroll.reader";

export type Reader = {
  theme: "dark" | "light";
  size: "small" | "normal" | "large";
  width: "narrow" | "normal" | "wide";
};

export const DEFAULT_READER: Reader = { theme: "dark", size: "normal", width: "normal" };

const SIZES = { small: "0.98rem", normal: "1.1rem", large: "1.3rem" } as const;
const WIDTHS = { narrow: "52ch", normal: "68ch", wide: "92ch" } as const;

const pick = <T extends string>(value: unknown, allowed: readonly T[], fallback: T): T =>
  allowed.includes(value as T) ? (value as T) : fallback;

export const readerStore = {
  read(): Reader {
    try {
      const saved = JSON.parse(localStorage.getItem(KEY) ?? "{}") as Partial<Reader> | null;
      return {
        theme: pick(saved?.theme, ["dark", "light"], DEFAULT_READER.theme),
        size: pick(saved?.size, Object.keys(SIZES) as Reader["size"][], DEFAULT_READER.size),
        width: pick(saved?.width, Object.keys(WIDTHS) as Reader["width"][], DEFAULT_READER.width),
      };
    } catch {
      return DEFAULT_READER;
    }
  },
  write: (reader: Reader) => localStorage.setItem(KEY, JSON.stringify(reader)),
};

export function applyReader(reader: Reader, root: HTMLElement = document.documentElement) {
  root.dataset.theme = reader.theme;
  root.style.setProperty("--read-size", SIZES[reader.size]);
  root.style.setProperty("--read-width", WIDTHS[reader.width]);
}

const choices = {
  theme: [["dark", "Dark"], ["light", "Light"]],
  size: [["small", "Small"], ["normal", "Normal"], ["large", "Large"]],
  width: [["narrow", "Narrow"], ["normal", "Normal"], ["wide", "Wide"]],
} as const;

const titles = { theme: "Theme", size: "Text size", width: "Text width" } as const;

/** A small menu for the way the story is shown; kept in this browser only. */
export function ReaderSettings() {
  const [reader, setReader] = useState(readerStore.read);
  useEffect(() => {
    applyReader(reader);
    readerStore.write(reader);
  }, [reader]);
  return (
    <details className="reader">
      <summary>Reading</summary>
      <div className="reader-menu">
        {(Object.keys(choices) as (keyof Reader)[]).map((key) => (
          <label key={key}>
            {titles[key]}
            <select value={reader[key]} onChange={(e) => setReader({ ...reader, [key]: e.target.value })}>
              {choices[key].map(([value, name]) => <option key={value} value={value}>{name}</option>)}
            </select>
          </label>
        ))}
      </div>
    </details>
  );
}
