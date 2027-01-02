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
    const trip = rest.kind === "travel";
    // Characters at 0 HP are not asked about a fight.
    if (resting || trip || me.hp > 0) {
      const what = trip ? `travelling to ${rest.place}` : PROPOSALS[rest.kind];
      notices.push({
        id: "proposal",
        text: `${who} suggests ${what}. Your answer is needed.`,
        panel: resting ? "Rest" : trip ? "Known places" : "Encounter",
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
  if (me.choices?.length && !snapshot.encounter.enemies.some((e) => e.hp > 0)) {
    notices.push({
      id: "features",
      text: "You have class features to choose.",
      panel: "Choose your features",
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

/** What is waiting on a human Dungeon Master. */
export function dmNoticesFor(snapshot: Snapshot): Notice[] {
  const notices: Notice[] = [];
  const waiting = snapshot.turns.filter((t) => !t.narrative && t.character_id).length;
  if (waiting) {
    notices.push({
      id: "dm-reply",
      text: `${waiting} ${waiting === 1 ? "action needs" : "actions need"} your reply as DM.`,
      panel: "Dungeon Master",
    });
  }
  const active = activeTurnId(snapshot);
  const monster = snapshot.encounter.enemies.find((e) => e.id === active);
  if (monster) {
    notices.push({
      id: "dm-monster",
      text: `${monster.name}'s turn: choose what it does.`,
      panel: "Dungeon Master",
    });
  }
  return notices;
}

/** A banner that stays until the player has dealt with it, and marks the tab title. */
export function Notifications({ notices, onShow }: {
  notices: Notice[];
  /** Called first, so a hidden column can be brought into view. */
  onShow?: (panel: string) => void;
}) {
  const waiting = notices.length > 0;
  useEffect(() => {
    const title = "Chronoscroll Engine";
    document.title = waiting ? `● Your move – ${title}` : title;
    return () => {
      document.title = title;
    };
  }, [waiting]);

  const show = (panel: string) => {
    onShow?.(panel);
    setTimeout(() => document
      .querySelector(`[aria-label="${panel}"]`)
      ?.scrollIntoView?.({ behavior: "smooth", block: "center" }));
  };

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
