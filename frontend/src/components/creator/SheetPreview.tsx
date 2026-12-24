import { useEffect, useState } from "react";
import { api, type Character, type Rules } from "../../api";
import { CharacterSheet } from "../CharacterSheet";

/** The finished sheet as the server would make it. Nothing is saved by looking. */
export function SheetPreview({ rules, token, body }: {
  rules: Rules;
  token: string;
  /** The creation request as JSON, so that an unchanged one is not sent again. */
  body: string;
}) {
  const [sheet, setSheet] = useState<Character | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let current = true; // a reply to earlier choices is ignored
    setSheet(null);
    setError(null);
    api<Character>("/character/preview", { token, body: JSON.parse(body) })
      .then((made) => { if (current) setSheet(made); })
      .catch((problem) => {
        if (current) setError(problem instanceof Error ? problem.message : "No preview");
      });
    return () => { current = false; };
  }, [body, token]);
  return (
    <section className="preview" aria-label="Preview of the character sheet">
      {error && <p className="error" role="alert">{error}</p>}
      {!sheet && !error && <p className="subtitle">Drawing up the sheet&hellip;</p>}
      {sheet && <CharacterSheet character={sheet} rules={rules} />}
    </section>
  );
}
