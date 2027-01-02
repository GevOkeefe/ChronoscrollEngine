import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Snapshot } from "../api";
import { Settings } from "./Settings";

const table = (session: object = {}) => ({
  session: { id: "s1", provider_id: "p", model_id: "gemma", dm_player_id: null, journal_on: true, ...session },
  players: [
    { id: "p1", display_name: "Ada", is_host: true, linked: false },
    { id: "p2", display_name: "Bo", is_host: false, linked: false },
  ],
  turns: [], usage: { input: 9000, output: 800, cached: 0, turns: 5 },
}) as unknown as Snapshot;

let calls: [string, string | undefined, unknown][];
let answer: () => Response;
const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });
beforeEach(() => {
  calls = [];
  answer = () => json({});
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    if (url.endsWith("/models")) return json({ providers: [] });
    calls.push([url, init.method, init.body ? JSON.parse(String(init.body)) : null]);
    return answer();
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

/** The window with the button that opens it, as on the page. */
function Page({ snapshot = table(), playerId = "p1" }: { snapshot?: Snapshot; playerId?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button onClick={() => setOpen(true)}>Open</button>
      {open && <Settings snapshot={snapshot} token="t" playerId={playerId} disabled={false}
        alerts={false} onAlerts={() => undefined} onClose={() => setOpen(false)} />}
    </>
  );
}
const openIt = async (props: Parameters<typeof Page>[0] = {}) => {
  render(<Page {...props} />);
  await userEvent.click(screen.getByText("Open"));
  await waitFor(() => expect(screen.getByRole("dialog", { name: "Settings" })).toBeTruthy());
};

test("the host finds every setting; another player only reads who the DM is", async () => {
  await openIt();
  for (const name of ["Dungeon Master", /DM model/, "Replies", "Encounters on the road", "Keep a journal for the AI", "Theme", "Text size"]) {
    expect(screen.getByLabelText(name, { selector: "select, input" })).toBeTruthy();
  }
  expect(screen.getByText(/Tokens: 9k in/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "New code" })).toBeTruthy();
  cleanup();
  await openIt({ playerId: "p2" });
  const section = screen.getByRole("region", { name: "Dungeon Master" });
  expect(section.textContent).toContain("Dungeon Master: AI");
  expect(section.textContent).toContain("DM model: gemma");
  expect(section.querySelectorAll("select, input, button")).toHaveLength(0);
  expect(screen.queryByRole("button", { name: "New code" })).toBeNull();
  expect(screen.getByRole("button", { name: "Export story" })).toBeTruthy();
});

test("a person as DM hides what only concerns the AI", async () => {
  await openIt({ snapshot: table({ dm_player_id: "p2" }) });
  expect(screen.queryByLabelText(/DM model/)).toBeNull();
  expect(screen.queryByLabelText("Replies")).toBeNull();
  expect(screen.queryByLabelText("Encounters on the road")).toBeNull();
  expect(screen.queryByLabelText("Keep a journal for the AI")).toBeNull();
});

test("the journal switch sends the host's choice, and a failure is shown in the window", async () => {
  await openIt();
  await userEvent.click(screen.getByLabelText("Keep a journal for the AI"));
  expect(calls).toEqual([["/api/session/s1/journal", "PATCH", { on: false }]]);
  answer = () => json({ detail: "The game is gone" }, 404);
  await userEvent.click(screen.getByRole("button", { name: "Export story" }));
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toBe("The game is gone");
  expect(screen.getByRole("dialog").contains(alert)).toBe(true);
});

test("focus enters, stays inside and goes back; Escape closes", async () => {
  await openIt();
  const box = screen.getByRole("dialog");
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Close" }));
  await userEvent.tab({ shift: true }); // backwards from the first control
  expect(box.contains(document.activeElement)).toBe(true);
  await userEvent.tab();
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "Close" }));
  (document.activeElement as HTMLElement).blur(); // as when a busy button is disabled
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(document.activeElement).toBe(screen.getByText("Open"));
});

test("Escape on a question closes the question, not the settings", async () => {
  await openIt();
  await userEvent.click(screen.getByRole("button", { name: "New code" }));
  expect(screen.getByRole("alertdialog")).toBeTruthy();
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(screen.getByRole("dialog", { name: "Settings" })).toBeTruthy();
  expect(calls).toEqual([]);
  await userEvent.click(screen.getByRole("button", { name: "New code" }));
  await userEvent.click(screen.getAllByRole("button", { name: "New code" }).at(-1)!);
  expect(calls).toEqual([["/api/session/s1/join-code", "POST", null]]);
});
