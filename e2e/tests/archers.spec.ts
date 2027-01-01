import { createGame, expect, joinGame, makeCharacter, story, test } from "../play";
import { expectTidy } from "../tidy";

test("veterans shoot, one stays back, and a blow draws it into the melee", async ({ page: host, seat }) => {
  const code = await createGame(host, "The Narrow Pass");
  await host.getByRole("button", { name: "Settings" }).click();
  const settings = host.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("combobox", { name: "Dungeon Master" }).selectOption({ label: "Host (you)" });
  await settings.getByRole("button", { name: "Close" }).click();
  const player = await seat();
  await joinGame(player, code);
  await makeCharacter(player, "Bo", "Barbarian", 5);

  const panel = host.getByRole("region", { name: "Dungeon Master" });
  await panel.getByLabel("Find a creature").fill("veteran");
  await panel.getByRole("listbox", { name: "Creature" }).selectOption("veteran");
  await panel.getByLabel("How many").fill("2");
  await panel.getByRole("button", { name: "Do it" }).click();
  await expect(panel.getByText(/Veteran \d: .*, shoots from afar/)).toHaveCount(1);
  await expectTidy(host, "a creature that shoots, in the Dungeon Master's panel");
  const list = player.locator(".enemies li"); // the turn order names them too
  const back = list.filter({ hasText: "shoots from afar" });
  await expect(back).toHaveCount(1);
  await expectTidy(player, "a creature that shoots from afar");

  const attack = panel.getByRole("button", { name: "Attack", exact: true });
  const mine = player.getByRole("region", { name: "Combat" }).getByText("Bo’s turn");
  const shot = player.locator(".dice-log li", { hasText: /Veteran \d attacks Bo from afar \(Heavy Crossbow\)/ });
  // Whose turn it is, is read from the host's page only: two browsers do not change at the same moment.
  const play = async (bo: () => Promise<void>) => {
    const told = await story(host).count();
    if (await attack.isVisible()) await attack.click();
    else {
      await expect(mine).toBeVisible();
      await bo();
      await player.getByRole("button", { name: "Take action" }).click();
    }
    await expect(story(host)).toHaveCount(told + 1);
  };
  const wait = async () => {
    await player.getByLabel("Action type").selectOption({ label: "Hold back" });
  };
  for (let turns = 0; turns < 6 && (await shot.count() === 0 || await attack.isVisible()); turns++) await play(wait);
  await expect(shot.first()).toBeVisible();

  const name = (await back.textContent())!.match(/Veteran \d/)![0];
  await play(async () => {
    await player.getByLabel("Action type").selectOption({ label: "Attack" });
    await player.getByRole("form", { name: "Your action" }).getByLabel("Target").selectOption({ label: name });
  });
  await expect(list.filter({ hasText: name })).not.toContainText("shoots from afar");
});
