import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Snapshot } from "../api";
import { PlaceLine } from "./PlaceLine";

const table = (place: object | null, dm_player_id: string | null = null) =>
  ({ session: { id: "s1", dm_player_id }, place }) as unknown as Snapshot;
const MINE = { kind: "underground", name: "the old mine" };
const seat = { token: "t", playerId: "p1", disabled: false };

let calls: [string, string | undefined, unknown][];
beforeEach(() => {
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit) => {
    calls.push([url, init.method, init.body ? JSON.parse(String(init.body)) : null]);
    return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

test("everyone reads where the party is, and a plain player changes nothing", () => {
  const { container, rerender } = render(<PlaceLine {...seat} snapshot={table(MINE)} isHost={false} />);
  expect(container.textContent).toBe("The old mine · underground");
  expect(screen.queryByRole("button")).toBeNull();
  rerender(<PlaceLine {...seat} snapshot={table({ kind: "road", name: "" })} isHost={false} />);
  expect(container.textContent).toBe("Road or open country");
  rerender(<PlaceLine {...seat} snapshot={table(null)} isHost />);
  expect(container.textContent).toBe("");
});

test("the host corrects the kind and cannot type a name", async () => {
  render(<PlaceLine {...seat} snapshot={table(MINE)} isHost />);
  await userEvent.click(screen.getByRole("button", { name: "Change the place" }));
  expect(screen.queryByRole("textbox")).toBeNull();
  await userEvent.selectOptions(screen.getByLabelText("Kind of place"), "Village or town");
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(calls).toEqual([["/api/session/s1/place", "PATCH", { kind: "settlement", name: "", light: "" }]]);
  expect(screen.getByRole("button", { name: "Change the place" })).toBeTruthy();
});

test("a human Dungeon Master names the place, and the host then leaves it alone", async () => {
  const { rerender } = render(<PlaceLine {...seat} snapshot={table(null, "p1")} isHost={false} />);
  expect(screen.getByText("No place set")).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "Change the place" }));
  await userEvent.type(screen.getByLabelText("Name of the place"), " the Sunken Abbey ");
  await userEvent.selectOptions(screen.getByLabelText("Kind of place"), "Swamp");
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(calls[0][2]).toEqual({ kind: "swamp", name: "the Sunken Abbey", light: "" });
  rerender(<PlaceLine {...seat} snapshot={table(MINE, "p2")} isHost />);
  expect(screen.queryByRole("button")).toBeNull();
});

test("the dark says who has a light and who sees nothing, and the light can go out", async () => {
  const dark = { ...MINE, light: "dark" } as const;
  const shot = (light: Snapshot["light"]) => ({ ...table(dark), light }) as Snapshot;
  const { container, rerender } = render(
    <PlaceLine {...seat} isHost={false} snapshot={shot({ bearer: "Mira", doused: false, blind: [] })} />);
  expect(container.textContent).toContain("underground · dark");
  expect(container.textContent).toContain("Mira has a light");
  await userEvent.click(screen.getByRole("button", { name: "Put out the light" }));
  expect(calls).toEqual([["/api/session/s1/light", "PUT", { lit: false }]]);
  rerender(<PlaceLine {...seat} isHost={false}
    snapshot={shot({ bearer: "Mira", doused: true, blind: ["Mira", "Bo"] })} />);
  expect(container.textContent).toContain("the light is out · Mira, Bo cannot see");
  await userEvent.click(screen.getByRole("button", { name: "Light the way" }));
  expect(calls[1]).toEqual(["/api/session/s1/light", "PUT", { lit: true }]);
  rerender(<PlaceLine {...seat} isHost={false} snapshot={shot({ bearer: "", doused: false, blind: ["Bo"] })} />);
  expect(container.textContent).toContain("nobody has a light");
  expect(screen.queryByRole("button")).toBeNull();
});

test("the time of day is shown, and the host moves it on", async () => {
  const at = (place: object | null) =>
    ({ ...table(place), clock: { day: 3, time: "19:10", part: "dusk" } }) as Snapshot;
  const { container, rerender } = render(<PlaceLine {...seat} snapshot={at(null)} isHost />);
  expect(container.textContent).toBe("Day 3, dusk");
  rerender(<PlaceLine {...seat} snapshot={at(MINE)} isHost />);
  await userEvent.click(screen.getByRole("button", { name: "Change the place" }));
  await userEvent.selectOptions(screen.getByLabelText("Time of day"), "It is night now");
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(calls[0][2]).toEqual({ kind: "underground", name: "", light: "", time: "night" });
});
