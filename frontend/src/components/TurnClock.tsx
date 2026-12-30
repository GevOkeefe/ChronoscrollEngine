import { useEffect, useState } from "react";

/** What the server says about the time left, with the moment it ends on this computer. */
export interface TurnTime {
  seconds: number;
  left: number;
  paused: boolean;
  until: number;
}

const HURRY_SECONDS = 15;

const secondsTo = (until: number) => Math.max(0, Math.ceil((until - Date.now()) / 1000));

/** The time left for the turn that is up. The server keeps the time; this only shows it. */
export function TurnClock({ clock }: { clock: TurnTime }) {
  const [, tick] = useState(0);
  useEffect(() => {
    if (clock.paused) return;
    const timer = setInterval(() => tick((n) => n + 1), 500);
    return () => clearInterval(timer);
  }, [clock]);

  if (clock.paused) {
    return <span className="turn-clock" title="It starts again when somebody acts">Timer paused</span>;
  }
  const left = secondsTo(clock.until);
  const hurry = left <= HURRY_SECONDS;
  return (
    <>
      <span className={`turn-clock${hurry ? " hurry" : ""}`} role="timer" aria-label="Time left">
        {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")}
      </span>
      {/* Read out once, not every second. */}
      <span className="sr-only" role="status">
        {hurry && `${HURRY_SECONDS} seconds left for this turn`}
      </span>
    </>
  );
}
