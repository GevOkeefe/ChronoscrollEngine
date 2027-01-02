import { createGame, endTurn, expect, joinGame, makeCharacter, test } from "../play";
import { expectTidy } from "../tidy";

test("a crocodile holds on until its prey breaks free, and the paralyzed hold back", async ({ page: host, seat }) => {
  const code = await createGame(host, "The Flooded Crypt");
  await host.getByRole("button", { name: "Settings" }).click();
  const settings = host.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("combobox", { name: "Dungeon Master" }).selectOption({ label: "Host (you)" });
  await settings.getByRole("button", { name: "Close" }).click();
  const player = await seat();
  await joinGame(player, code);
  await makeCharacter(player, "Bo", "Fighter", 5);

  const panel = host.getByRole("region", { name: "Dungeon Master" });
  await panel.getByLabel("Find a creature").fill("crocodile");
  await panel.getByRole("listbox", { name: "Creature" }).selectOption("crocodile");
  await panel.getByRole("button", { name: "Do it" }).click();
  await expect(player.getByRole("region", { name: "Combat" })).toBeVisible();

  const kind = player.getByLabel("Action type");
  const go = player.getByRole("button", { name: "Take action" });
  const attack = panel.getByRole("button", { name: "Attack", exact: true });
  const grip = player.getByText(/Grappled, Restrained from Crocodile.*Break free: DC 12/);
  const mine = player.getByRole("region", { name: "Combat" }).getByText("Bo’s turn");
  const next = async () => { // whoever's turn it is, once both pages agree
    await expect.poll(async () => await attack.isVisible() !== await mine.isVisible()).toBe(true);
    return await attack.isVisible() ? "crocodile" : "player";
  };
  const moved = async (step: () => Promise<void>) => {
    const line = player.locator(".dice-log li");
    const before = await line.count();
    await step();
    await expect.poll(() => line.count()).toBeGreaterThan(before);
  };
  for (let n = 0; n < 24 && !await grip.isVisible(); n++) {
    if (await next() === "crocodile") await moved(() => attack.click());
    else {
      await kind.selectOption({ label: "Hold back" });
      await moved(() => go.click());
      await endTurn(player);
    }
  }
  await expect(grip).toBeVisible();
  await expectTidy(player, "held by a crocodile");

  while (await next() === "crocodile") {
    await moved(() => panel.getByRole("button", { name: "Hold back" }).click());
  }
  await kind.selectOption({ label: "Break free" });
  await expectTidy(player, "breaking free");
  await moved(() => go.click());
  await endTurn(player);
  await expect(player.locator(".dice-log li", { hasText: /to break free vs DC 12/ }).first()).toBeVisible();

  await panel.getByLabel("Action", { exact: true }).selectOption({ label: "Set a condition" });
  await panel.getByLabel("Condition").selectOption({ label: "Paralyzed" });
  await panel.getByRole("button", { name: "Do it" }).click();
  await expect(player.getByText(/You are paralyzed: you can only hold back/)).toBeVisible();
  await expect(kind).toBeHidden();
  await expectTidy(player, "paralyzed");
});
