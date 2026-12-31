/** A description from the rules reference, folded away until asked for. */
export function About({ name, text }: { name: string; text?: string }) {
  if (!text) return null;
  return (
    <details className="about">
      <summary aria-label={`About ${name}`}>About</summary>
      <p>{text}</p>
    </details>
  );
}
