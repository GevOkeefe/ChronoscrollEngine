import { createGame, expect, joinGame, makeCharacter, test } from "../play";
import { expectTidy } from "../tidy";

test("a devil's wound bleeds until it is stanched or cured", async ({ page: host, seat }) => {
  const code = await createGame(host, "The Bleeding Gate");
  await host.getByRole("button", { name: "Settings" }).click();
  const settings = host.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("combobox", { name: "Dungeon Master" }).selectOption({ label: "Host (you)" });
  await settings.getByRole("button", { name: "Close" }).click();
  const player = await seat();
  await joinGame(player, code);
  await makeCharacter(player, "Bo", "Fighter", 5);

  const panel = host.getByRole("region", { name: "Dungeon Master" });
  await panel.getByLabel("Find a creature").fill("bearded");
  await panel.getByRole("listbox", { name: "Creature" }).selectOption("bearded-devil");
  await panel.getByRole("button", { name: "Do it" }).click();
  await expect(player.getByRole("region", { name: "Combat" })).toBeVisible();
  const tool = panel.getByLabel("Action", { exact: true });
  await tool.selectOption({ label: "Heal a character" });
  await panel.getByLabel("Dice").fill("10d10");

  const kind = player.getByLabel("Action type");
  const go = player.getByRole("button", { name: "Take action" });
  const attack = panel.getByRole("button", { name: "Attack", exact: true });
  const wound = player.getByText(/Infernal wound from Bearded Devil.*Stanch it with a Medicine check \(DC 12\)/);
  const mine = player.getByRole("region", { name: "Combat" }).getByText("Bo’s turn");
  const next = async () => {
    await expect.poll(async () => await attack.isVisible() !== await mine.isVisible()).toBe(true);
    return await attack.isVisible() ? "devil" : "player";
  };
  const line = player.locator(".dice-log li");
  const moved = async (step: () => Promise<void>) => {
    const before = await line.count();
    await step();
    await expect.poll(() => line.count()).toBeGreaterThan(before);
  };
  for (let n = 0; n < 60 && !await wound.isVisible(); n++) {
    if (await next() === "devil") await moved(() => attack.click());
    else {
      // Kept on their feet until the glaive leaves its mark.
      await moved(() => panel.getByRole("button", { name: "Do it" }).click());
      await kind.selectOption({ label: "Hold back" });
      await moved(() => go.click());
    }
  }
  await expect(wound).toBeVisible();
  while (await next() === "devil") {
    await moved(() => panel.getByRole("button", { name: "Hold back" }).click());
  }
  await expect(line.filter({ hasText: /^Infernal wound: Bo takes/ }).first()).toBeVisible();
  await expectTidy(player, "bleeding");

  await kind.selectOption({ label: "Stanch the wound" });
  await expectTidy(player, "stanching");
  await moved(() => go.click());
  await expect(line.filter({ hasText: /to stanch the wound vs DC 12/ }).first()).toBeVisible();

  if (await wound.isVisible()) { // the check failed: the Dungeon Master helps
    await tool.selectOption({ label: "Cure lasting harm" });
    await panel.getByRole("button", { name: "Do it" }).click();
  }
  await expect(wound).toBeHidden();
  await expect(player.getByRole("option", { name: "Stanch the wound" })).toHaveCount(0);
});
