import { createGame, expect, joinGame, makeCharacter, test } from "../play";
import { expectTidy } from "../tidy";

test("a cult fanatic casts its spells, and the table sees which", async ({ page: host, seat }) => {
  const code = await createGame(host, "The Red Chapel");
  await host.getByRole("button", { name: "Settings" }).click();
  const settings = host.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("combobox", { name: "Dungeon Master" }).selectOption({ label: "Host (you)" });
  await settings.getByRole("button", { name: "Close" }).click();
  const player = await seat();
  await joinGame(player, code);
  await makeCharacter(player, "Bo", "Fighter", 5);

  const panel = host.getByRole("region", { name: "Dungeon Master" });
  await panel.getByLabel("Find a creature").fill("cult fanatic");
  await panel.getByRole("listbox", { name: "Creature" }).selectOption("cult-fanatic");
  await panel.getByRole("button", { name: "Do it" }).click();
  await expect(panel.getByText(/spell slots left: 4 of level 1, 3 of level 2/)).toBeVisible();

  const attack = panel.getByRole("button", { name: "Attack", exact: true });
  const mine = player.getByRole("region", { name: "Combat" }).getByText("Bo’s turn");
  await expect.poll(async () => await attack.isVisible() !== await mine.isVisible()).toBe(true);
  if (await mine.isVisible()) {
    await player.getByLabel("Action type").selectOption({ label: "Hold back" });
    await player.getByRole("button", { name: "Take action" }).click();
  }
  await attack.click();
  await expect(player.locator(".dice-log li", { hasText: "casts Hold Person (level 2)" })).toBeVisible();
  await expect(panel.getByText(/2 of level 2/)).toBeVisible();
  await expectTidy(host, "a caster in the Dungeon Master's panel");
  await expectTidy(player, "after a creature's spell");
});
