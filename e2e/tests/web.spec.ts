import { createGame, endTurn, expect, hitPoints, joinGame, makeCharacter, test } from "../play";
import { expectTidy } from "../tidy";

test("a spider's web holds a hero, who cuts it", async ({ page: host, seat }) => {
  const code = await createGame(host, "The Silken Hollow");
  await host.getByRole("button", { name: "Settings" }).click();
  const settings = host.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("combobox", { name: "Dungeon Master" }).selectOption({ label: "Host (you)" });
  await settings.getByRole("button", { name: "Close" }).click();
  const player = await seat();
  await joinGame(player, code);
  await makeCharacter(player, "Bo", "Fighter", 5);

  const panel = host.getByRole("region", { name: "Dungeon Master" });
  const tool = panel.getByLabel("Action", { exact: true });
  const doIt = panel.getByRole("button", { name: "Do it" });
  await panel.getByLabel("Find a creature").fill("giant spider");
  await panel.getByRole("listbox", { name: "Creature" }).selectOption("giant-spider");
  await doIt.click();
  const combat = player.getByRole("region", { name: "Combat" });
  await expect(combat).toBeVisible();

  const kind = player.getByLabel("Action type");
  const go = player.getByRole("button", { name: "Take action" });
  const attack = panel.getByRole("button", { name: "Attack", exact: true });
  const mine = combat.getByText("Bo’s turn");
  const line = player.locator(".dice-log li");
  const moved = async (step: () => Promise<void>) => {
    const before = await line.count();
    await step();
    await expect.poll(() => line.count()).toBeGreaterThan(before);
  };
  const spiders = async () => { // whoever's turn it is, once both pages agree
    await expect.poll(async () => await attack.isVisible() !== await mine.isVisible()).toBe(true);
    return attack.isVisible();
  };
  // The dice are real: the web is thrown until it holds, and cut at until it gives.
  const held = player.getByText(/Restrained from Giant Spider/);
  let cutting = false;
  for (let n = 0; n < 60 && !(cutting && !await held.isVisible()); n++) {
    if (parseInt((await hitPoints(player).textContent())!) < 24) { // two bites could end it
      await tool.selectOption({ label: "Heal a character" });
      await panel.getByLabel("Dice").fill("10d10");
      await moved(() => doIt.click());
    }
    if (await spiders()) await moved(() => attack.click());
    else if (await held.isVisible()) {
      await kind.selectOption({ label: "Cut the web" });
      if (!cutting) await expectTidy(player, "cutting a web");
      cutting = true;
      await moved(() => go.click());
      await endTurn(player);
    } else {
      await kind.selectOption({ label: "Hold back" });
      await moved(() => go.click());
    }
  }
  expect(cutting).toBe(true);
  await expect(line.filter({ hasText: /^Bo cuts at the web around Bo with/ }).first()).toBeVisible();
  await expect(held).toBeHidden();
});
