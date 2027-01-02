import { useEffect, useState } from "react";

const KEY = "chronoscroll.turnAlerts";

/** True when the turn has just passed to this character. */
export function turnJustCame(previous: string | null, current: string | null, mine?: string) {
  return Boolean(mine) && current === mine && previous !== mine;
}

const supported = () => typeof Notification !== "undefined";

/** Shows a browser notification when it becomes your turn and the tab is in the background. */
export function useTurnAlert(turnId: string | null, mineId: string | undefined, enabled: boolean) {
  const [previous, setPrevious] = useState<string | null>(turnId);
  useEffect(() => {
    if (turnId === previous) return;
    setPrevious(turnId);
    if (
      enabled && supported() && Notification.permission === "granted" && document.hidden
      && turnJustCame(previous, turnId, mineId)
    ) {
      new Notification("Your turn", { body: "The party is waiting for you.", tag: "chronoscroll-turn" });
    }
  }, [turnId, previous, mineId, enabled]);
}

/** A nudge from another player also reaches a background tab, if turn alerts are on. */
export function useNudgeAlert(nudge: { from: string; count: number } | null, enabled: boolean) {
  const count = nudge?.count ?? 0;
  const from = nudge?.from ?? "";
  useEffect(() => {
    if (count && enabled && supported() && Notification.permission === "granted" && document.hidden) {
      new Notification("Your turn", { body: `${from} is waiting for you.`, tag: "chronoscroll-turn" });
    }
  }, [count, from, enabled]);
}

/** The turn waits for an answer, and not for long: that reaches a background tab as well. */
export function useQuestionAlert(title: string | null, enabled: boolean) {
  useEffect(() => {
    if (title && enabled && supported() && Notification.permission === "granted" && document.hidden) {
      new Notification(`${title}?`, { body: "Decide quickly.", tag: "chronoscroll-question" });
    }
  }, [title, enabled]);
}

/** Opt-in switch; the browser asks for permission only when it is turned on. */
export function TurnAlertToggle({ enabled, onChange }: {
  enabled: boolean;
  onChange: (on: boolean) => void;
}) {
  const [note, setNote] = useState("");
  if (!supported()) return null;
  const toggle = async () => {
    if (enabled) return onChange(false);
    const answer = Notification.permission === "default"
      ? await Notification.requestPermission() : Notification.permission;
    setNote(answer === "granted" ? "" : "Notifications are blocked in this browser.");
    onChange(answer === "granted");
  };
  return (
    <>
      <button type="button" className="quiet" aria-pressed={enabled} onClick={toggle}>
        Turn alerts: {enabled ? "on" : "off"}
      </button>
      {note && <span className="error" role="alert">{note}</span>}
    </>
  );
}

export const turnAlertPreference = {
  read: () => localStorage.getItem(KEY) === "on",
  write: (on: boolean) => (on ? localStorage.setItem(KEY, "on") : localStorage.removeItem(KEY)),
};
