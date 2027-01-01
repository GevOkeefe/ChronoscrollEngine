import { createGame, expect, joinGame, makeCharacter, story, test } from "../play";
import { expectTidy } from "../tidy";

test("a boar charges once, when it closes in", async ({ page: host, seat }) => {
  const code = await createGame(host, "The Boar Hunt");
  await host.getByRole("button", { name: "Settings" }).click();
  const settings = host.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("combobox", { name: "Dungeon Master" }).selectOption({ label: "Host (you)" });
  await settings.getByRole("button", { name: "Close" }).click();
  const player = await seat();
  await joinGame(player, code);
  await makeCharacter(player, "Bo", "Fighter", 5);

  const panel = host.getByRole("region", { name: "Dungeon Master" });
  await panel.getByLabel("Find a creature").fill("boar");
  await panel.getByRole("listbox", { name: "Creature" }).selectOption("boar");
  await panel.getByRole("button", { name: "Do it" }).click();
  await expect(panel.getByText(/Boar 1: /)).toBeVisible();

  const attack = panel.getByRole("button", { name: "Attack", exact: true });
  const next = async () => {
    const told = await story(host).count();
    if (await attack.isVisible()) await attack.click();
    else {
      await player.getByLabel("Action type").selectOption({ label: "Hold back" });
      await player.getByRole("button", { name: "Take action" }).click();
    }
    await expect(story(host)).toHaveCount(told + 1);
  };
  const line = (text: RegExp) => player.locator(".dice-log li", { hasText: text });
  for (let turns = 0; turns < 2; turns++) await next();
  await expect(line(/Boar 1 attacks Bo in a charge \(Tusk\)/)).toHaveCount(1);
  await expectTidy(player, "after a charge");
  for (let turns = 0; turns < 2; turns++) await next();
  await expect(line(/Boar 1 attacks Bo/)).toHaveCount(2);
  await expect(line(/in a charge/)).toHaveCount(1);
});
