import { useState, type KeyboardEvent, type ReactNode } from "react";
import { PLACES, type KnownPlace, type PlaceKind, type Road } from "../api";
import { Modal } from "./Modal";

/** Screen pixels to one step of the server's coordinates. */
const STEP = 92;
const MARGIN = { x: 76, y: 44 };

/** A small drawing for each kind of place, around (0, 0). */
const SYMBOLS: Record<PlaceKind, ReactNode> = {
  settlement: <path d="M-9 7V-1L-4 -6L1 -1V7ZM1 7V-3L5 -8L10 -3V7Z" />,
  road: <path d="M-7 8L-2 -8M7 8L2 -8M0 7V4M0 1V-2M0 -4V-6" />,
  forest: <path d="M-5 4L-10 4L-5 -7L0 4ZM-5 4V8M5 2L0 2L5 -9L10 2ZM5 2V8" />,
  underground: <path d="M-10 8C-10 -12 10 -12 10 8ZM-4 8C-4 -3 4 -3 4 8" />,
  ruins: <path d="M-10 8H10M-7 8V-6H-3V8M3 8V-1L7 -4V8" />,
  mountains: <path d="M-11 8L-4 -6L1 3L5 -3L11 8ZM-6.5 -1L-4 1L-1.7 -1.6" />,
  swamp: <path d="M-10 7H10M-6 7V-2M-9 1L-6 4L-3 0M5 7V-6M2 -2L5 2L8 -3" />,
  water: <path d="M-10 -4Q-5 -9 0 -4T10 -4M-10 2Q-5 -3 0 2T10 2M-10 8Q-5 3 0 8T10 8" />,
  desert: <path d="M-11 7Q-4 -4 2 7Q6 1 11 7ZM5 -5A3 3 0 1 0 5.1 -5" />,
  snow: <path d="M0 -9V9M-8 -4.5L8 4.5M-8 4.5L8 -4.5" />,
};

const key = (name: string) => name.toLowerCase().replace(/^the /, "").trim();
const hoursIn = (hours: number) => (hours === 1 ? "1 hour" : `${hours} hours`);

/** Two lines at most, so that names fit beside each other. */
function lines(name: string): string[] {
  if (name.length <= 16) return [name];
  const words = name.split(" ");
  let first = words.shift() ?? "";
  while (words.length && `${first} ${words[0]}`.length <= 16) first += ` ${words.shift()}`;
  const rest = words.join(" ");
  const short = (text: string) => (text.length > 18 ? `${text.slice(0, 17)}…` : text);
  return rest ? [short(first), short(rest)] : [short(first)];
}

/** The places and the ways between them, at the spots the server gave them. */
function Drawing({ places, roads, here, chosen, onChoose }: {
  places: KnownPlace[];
  roads: Road[];
  here: string;
  chosen?: string;
  /** Without it the drawing is only a picture, too small for names. */
  onChoose?: (name: string) => void;
}) {
  const at = new Map(places.map((p) => [key(p.name), { x: (p.x ?? 0) * STEP, y: (p.y ?? 0) * STEP }]));
  const spots = [...at.values()];
  const [left, top] = [Math.min(...spots.map((s) => s.x)), Math.min(...spots.map((s) => s.y))].map(Math.floor);
  const width = Math.max(...spots.map((s) => s.x)) - left + 2 * MARGIN.x;
  const height = Math.max(...spots.map((s) => s.y)) - top + 2 * MARGIN.y + 16;
  const press = (name: string) => (event: KeyboardEvent) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    onChoose?.(name);
  };
  return (
    <svg className="map" viewBox={`${left - MARGIN.x} ${top - MARGIN.y} ${width} ${height}`}
      {...(onChoose ? { width, height, role: "group", "aria-label": "Map" } : { "aria-hidden": true })}>
      {roads.map(({ between, hours }) => {
        const [a, b] = between.map((name) => at.get(key(name)));
        if (!a || !b) return null;
        return (
          <g key={between.join("|")}>
            <line className="way" x1={a.x} y1={a.y} x2={b.x} y2={b.y} />
            {onChoose && (
              <text className="hours" x={(a.x + b.x) / 2} y={(a.y + b.y) / 2 + 4}>{hours} h</text>
            )}
          </g>
        );
      })}
      {places.map(({ name, kind }) => {
        const { x, y } = at.get(key(name))!;
        const isHere = key(name) === here;
        const drawn = (
          <>
            {isHere && <circle className="here" r={21} />}
            <circle className="spot" r={16} />
            <g className="symbol">{SYMBOLS[kind]}</g>
          </>
        );
        if (!onChoose) return <g key={name} transform={`translate(${x} ${y})`}>{drawn}</g>;
        return (
          <g key={name} transform={`translate(${x} ${y})`} role="button" tabIndex={0}
            className={key(name) === key(chosen ?? "") ? "chosen" : undefined}
            aria-pressed={key(name) === key(chosen ?? "")}
            aria-label={`${name}, ${PLACES[kind].toLowerCase()}${isHere ? ", you are here" : ""}`}
            onClick={() => onChoose(name)} onKeyDown={press(name)}>
            {drawn}
            {lines(name).map((line, n) => <text key={n} y={34 + n * 14}>{line}</text>)}
          </g>
        );
      })}
    </svg>
  );
}

/** A small picture of the map that opens the large one. What can be done with a place is the
 * same as in the list beside it. */
export function MapView({ places, roads, here, mayCorrect, disabled, actions, onLength }: {
  places: KnownPlace[];
  roads: Road[];
  /** The name of the place the party is at, if it is on the map. */
  here: string;
  mayCorrect: boolean;
  disabled: boolean;
  actions: (place: KnownPlace, done: () => void) => ReactNode;
  onLength: (between: [string, string], hours: number) => void;
}) {
  const [open, setOpen] = useState(false);
  const [chosen, setChosen] = useState("");
  const place = places.find((p) => p.name === chosen);
  const close = () => setOpen(false);
  return (
    <>
      <button type="button" className="map-button" aria-label="Open the map" onClick={() => setOpen(true)}>
        <Drawing places={places} roads={roads} here={key(here)} />
      </button>
      {open && (
        <Modal label="Map" className="map-modal" onClose={close}>
          <h2>Map</h2>
          <div className="map-scroll">
            <Drawing places={places} roads={roads} here={key(here)} chosen={chosen} onChoose={setChosen} />
          </div>
          <div className="row map-chosen">
            {place ? (
              <>
                <span>
                  <strong>{place.name}</strong> <small>{PLACES[place.kind].toLowerCase()}
                    {place.hours ? `, ${hoursIn(place.hours)} from here` : ""}</small>
                </span>
                {actions(place, close)}
              </>
            ) : <small>Choose a place. The numbers are hours on foot.</small>}
          </div>
          {mayCorrect && roads.length > 0 && (
            <details>
              <summary>Correct the distances</summary>
              <ul className="ways">
                {roads.map(({ between, hours }) => (
                  <li key={`${between.join("|")}|${hours}`}>
                    <form onSubmit={(event) => {
                      event.preventDefault();
                      onLength(between, Number(new FormData(event.currentTarget).get("hours")));
                    }}>
                      <span>{between[0]} to {between[1]}</span>
                      <input name="hours" type="number" min={1} max={72} required defaultValue={hours}
                        aria-label={`Hours from ${between[0]} to ${between[1]}`} />
                      <button className="quiet" disabled={disabled}>Save</button>
                    </form>
                  </li>
                ))}
              </ul>
            </details>
          )}
          <div className="row"><button type="button" className="quiet" onClick={close}>Close</button></div>
        </Modal>
      )}
    </>
  );
}
