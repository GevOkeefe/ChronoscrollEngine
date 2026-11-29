import { useEffect } from "react";
import { activeTurnId, type Snapshot } from "../api";

export interface Notice {
  id: string;
  text: string;
  /** Accessible name of the panel where the player can respond. */
  panel: string;
}

const PROPOSALS: Record<string, string> = {
  short: "a short rest",
  long: "a long rest",
  flee: "fleeing",
  surrender: "surrendering",
  negotiate: "negotiating",
};

/** What is waiting on this player. Derived from server state, so it survives reloads. */
export function noticesFor(snapshot: Snapshot, characterId: string): Notice[] {
  const me = snapshot.characters.find((c) => c.id === characterId);
  if (!me || me.status === "dead") return [];
  const notices: Notice[] = [];
  const { rest } = snapshot;
  if (rest && !rest.plans[me.id]?.ready) {
    const who = snapshot.characters.find((c) => c.id === rest.proposed_by)?.name ?? "Someone";
    const resting = rest.kind === "short" || rest.kind === "long";
    // Characters at 0 HP are not asked about a fight.
    if (resting || me.hp > 0) {
      notices.push({
        id: "proposal",
        text: `${who} suggests ${PROPOSALS[rest.kind]}. Your answer is needed.`,
        panel: resting ? "Rest" : "Encounter",
      });
    }
  }
  if (me.level_up && !snapshot.encounter.enemies.some((e) => e.hp > 0)) {
    notices.push({
      id: "level",
      text: `You can reach level ${me.level_up.level}.`,
      panel: "Level up",
    });
  }
  if (activeTurnId(snapshot) === me.id) {
    notices.push({
      id: "turn",
      text: me.status === "dying" ? "Your turn: make a death saving throw." : "It is your turn.",
      panel: "Your action",
    });
  }
  return notices;
}

/** A banner that stays until the player has dealt with it, and marks the tab title. */
export function Notifications({ notices }: { notices: Notice[] }) {
  const waiting = notices.length > 0;
  useEffect(() => {
    const title = "Chronoscroll Engine";
    document.title = waiting ? `● Your move – ${title}` : title;
    return () => {
      document.title = title;
    };
  }, [waiting]);

  const show = (panel: string) =>
    document
      .querySelector(`[aria-label="${panel}"]`)
      ?.scrollIntoView?.({ behavior: "smooth", block: "center" });

  return (
    <div className="notices" role="status" aria-label="Notifications">
      {notices.map((notice) => (
        <div key={notice.id} className="banner">
          <span>{notice.text}</span>
          <button onClick={() => show(notice.panel)}>Show</button>
        </div>
      ))}
    </div>
  );
}
