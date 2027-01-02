import type { Page } from "@playwright/test";
import { createGame, expect, joinGame, makeCharacter, test } from "../play";
import { expectTidy } from "../tidy";

test("a dryad charms a hero and an ally shakes them out of it", async ({ page: host, seat }) => {
  const code = await createGame(host, "The Whispering Grove");
  await host.getByRole("button", { name: "Settings" }).click();
  const settings = host.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("combobox", { name: "Dungeon Master" }).selectOption({ label: "Host (you)" });
  await settings.getByRole("button", { name: "Close" }).click();
  const players = { Bo: await seat(), Cai: await seat() };
  for (const [name, page] of Object.entries(players)) {
    await joinGame(page, code);
    await makeCharacter(page, name, "Fighter", 5);
  }

  const panel = host.getByRole("region", { name: "Dungeon Master" });
  const tool = panel.getByLabel("Action", { exact: true });
  const attack = panel.getByRole("button", { name: "Attack", exact: true });
  // Everything about the turn is read from one page, so it always fits together.
  const combat = players.Bo.getByRole("region", { name: "Combat" });
  const line = players.Bo.locator(".dice-log li");
  const moved = async (step: () => Promise<void>) => {
    const before = await line.count();
    await step();
    await expect.poll(() => line.count()).toBeGreaterThan(before);
  };
  const meetDryad = async () => {
    await tool.selectOption({ label: "Add monsters" });
    await panel.getByLabel("Find a creature").fill("dryad");
    await panel.getByRole("listbox", { name: "Creature" }).selectOption("dryad");
    await panel.getByRole("button", { name: "Do it" }).click();
    await expect(combat).toBeVisible();
  };
  const fellDryad = async () => {
    await tool.selectOption({ label: "Harm a monster" });
    await panel.getByLabel("Dice").fill("20d10");
    await panel.getByRole("button", { name: "Do it" }).click();
    await expect(combat).toBeHidden();
  };
  const turn = async () => {
    let who = "";
    await expect.poll(async () => {
      who = /(Bo|Cai|Dryad \d+)’s turn/.exec(await combat.innerText())?.[1] ?? "";
      return who;
    }).not.toBe("");
    return who;
  };
  const act = async (page: Page, option: string) => {
    await page.getByLabel("Action type").selectOption({ label: option });
    await moved(() => page.getByRole("button", { name: "Take action" }).click());
  };

  // The dice are real: until Bo is under her charm when Cai's turn comes, another dryad tries.
  const charmed = players.Bo.getByText(/Charmed by Dryad \d+: you will not harm it/);
  let shaken = false;
  for (let fight = 0; fight < 25 && !shaken; fight++) {
    await meetDryad();
    let tried = false;
    while (!shaken) {
      const who = await turn();
      if (who === "Cai" && await charmed.isVisible()) {
        await expectTidy(players.Bo, "charmed");
        await players.Bo.getByLabel("Action type").selectOption({ label: "Attack" });
        await expect(players.Bo.getByText("No enemy to attack.").or(
          players.Bo.getByText("Waiting for Cai’s turn."))).toBeVisible();
        await players.Cai.getByLabel("Action type").selectOption({ label: "Shake an ally" });
        await expectTidy(players.Cai, "shaking");
        await act(players.Cai, "Shake an ally");
        shaken = true;
      } else if (who.startsWith("Dryad")) {
        if (tried) break;
        await moved(() => attack.click());
        tried = true;
      } else {
        if (tried && !await charmed.isVisible()) break;
        await act(players[who as "Bo" | "Cai"], "Hold back");
      }
    }
    if (!shaken) await fellDryad();
  }
  expect(shaken).toBe(true);
  await expect(line.filter({ hasText: "Cai shakes Bo" }).first()).toBeVisible();
  await expect(line.filter({ hasText: /^Bo wis save vs DC 14/ }).first()).toBeVisible();
});
