import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from "react";
import { api, useRequest } from "../api";

export interface Lookup {
  section: string;
  key?: string;
}

interface Section {
  key: string;
  label: string;
  entries: { key: string; name: string; summary: string }[];
}

const SHOWN = 200;

/** Bold and italic marks within a line. Everything is rendered as text, never as HTML. */
function inline(text: string): ReactNode[] {
  return text.split(/(\*\*\*[^*]+\*\*\*|\*\*[^*]+\*\*|\*[^*\s][^*]*\*)/).map((part, i) => {
    const marks = /^(\*{1,3})([\s\S]*?)\1$/.exec(part);
    if (!marks) return part;
    return marks[1] === "*" ? <em key={i}>{marks[2]}</em> : <strong key={i}>{marks[2]}</strong>;
  });
}

const cells = (line: string) => line.replace(/^\s*\||\|\s*$/g, "").split("|").map((c) => c.trim());

/** The little Markdown the rulebook uses: headings, lists and tables. */
export function Markdown({ text }: { text: string }) {
  const blocks: ReactNode[] = [];
  let rows: string[] = [];
  const closeTable = () => {
    if (!rows.length) return;
    const body = rows.filter((r) => !/^[\s|:-]+$/.test(r)).map(cells);
    blocks.push(
      <table key={blocks.length}>
        <tbody>
          {body.map((row, i) => (
            <tr key={i}>{row.map((cell, j) => <td key={j}>{inline(cell)}</td>)}</tr>
          ))}
        </tbody>
      </table>,
    );
    rows = [];
  };
  for (const line of text.split("\n")) {
    if (line.trim().startsWith("|")) {
      rows.push(line.trim());
      continue;
    }
    closeTable();
    if (!line.trim()) continue;
    const heading = /^(#+)\s*(.*)$/.exec(line);
    const bullet = /^\s*[-*]\s+(.*)$/.exec(line);
    const key = blocks.length;
    if (heading) {
      blocks.push(<h4 key={key} className={`h${heading[1].length}`}>{inline(heading[2])}</h4>);
    } else if (bullet) {
      blocks.push(<p key={key} className="bullet">{inline(bullet[1])}</p>);
    } else {
      blocks.push(<p key={key}>{inline(line)}</p>);
    }
  }
  closeTable();
  return <>{blocks}</>;
}

/** Browse everything in the rules reference. */
export function Reference({ start, onClose }: { start: Lookup; onClose: () => void }) {
  const [sections, setSections] = useState<Section[]>([]);
  const [at, setAt] = useState<Lookup>(start);
  const [search, setSearch] = useState("");
  const [page, setPage] = useState<{ name: string; text: string } | null>(null);
  const { error, run } = useRequest();
  const dialog = useRef<HTMLDivElement>(null);

  // Focus moves into the rulebook while it is open and returns to what opened it.
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    dialog.current?.querySelector<HTMLElement>("input[type=search]")?.focus();
    return () => before?.focus?.();
  }, []);
  const keepFocusInside = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key !== "Tab") return;
    const items = Array.from(dialog.current?.querySelectorAll<HTMLElement>(
      "button:not(:disabled), input, select, [tabindex]:not([tabindex='-1'])",
    ) ?? []);
    const first = items[0];
    const last = items[items.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
    }
  };

  useEffect(() => setAt(start), [start]);
  useEffect(() => {
    run(async () => setSections(await api<Section[]>("/reference")));
  }, [run]);
  useEffect(() => {
    setPage(null);
    if (!at.key) return;
    let current = true; // a slower, older request must not replace a newer page
    run(async () => {
      const found = await api<{ name: string; text: string }>(
        `/reference/${at.section}/${encodeURIComponent(at.key!)}`,
      );
      if (current) setPage(found);
    });
    return () => {
      current = false;
    };
  }, [at, run]);
  useEffect(() => {
    const escape = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [onClose]);

  const section = sections.find((s) => s.key === at.section);
  const wanted = search.trim().toLowerCase();
  const matches = (section?.entries ?? []).filter(
    (e) => `${e.name} ${e.summary}`.toLowerCase().includes(wanted),
  );

  return (
    <div className="reference" role="dialog" aria-modal="true" aria-label="Rulebook"
      ref={dialog} onKeyDown={keepFocusInside}>
      <div className="reference-box">
        <div className="reference-bar">
          <select
            aria-label="Rulebook section"
            value={at.section}
            onChange={(e) => {
              setSearch("");
              setAt({ section: e.target.value });
            }}
          >
            {sections.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
          </select>
          <input
            type="search" aria-label="Search the rulebook" placeholder="Search"
            value={search} onChange={(e) => setSearch(e.target.value)}
          />
          <button className="quiet" onClick={onClose}>Close</button>
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        <ul className="reference-list">
          {matches.slice(0, SHOWN).map((entry) => (
            <li key={entry.key}>
              <button
                className={entry.key === at.key ? "quiet current" : "quiet"}
                onClick={() => setAt({ section: at.section, key: entry.key })}
              >
                {entry.name} {entry.summary && <small>{entry.summary}</small>}
              </button>
            </li>
          ))}
          {matches.length > SHOWN && (
            <li><small>{matches.length - SHOWN} more: search to narrow the list.</small></li>
          )}
          {section && matches.length === 0 && <li><small>Nothing matches.</small></li>}
        </ul>
        <article className="reference-page">
          {page ? (
            <>
              <h3>{page.name}</h3>
              <Markdown text={page.text} />
            </>
          ) : (
            <p className="subtitle">Choose an entry to read it.</p>
          )}
          <p><small>
            From the System Reference Document. The game's own rules may differ: it plays
            out only what its README describes.
          </small></p>
        </article>
      </div>
    </div>
  );
}
