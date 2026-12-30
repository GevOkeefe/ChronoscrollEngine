import { act, createGame, expect, hitPoints, makeCharacter, story, test } from "../play";
import { expectTidy } from "../tidy";

test("one player makes a hero, wins a fight, loots, rests and comes back", async ({ page }) => {
  await page.goto("/");
  await expectTidy(page, "lobby");
  await createGame(page, "The Sunken Vault");
  await makeCharacter(page, "Ada", "Fighter", 5, (step) => expectTidy(page, step));

  await act(page, "I look around.");
  await expect(story(page).last()).toContainText("The dungeon answers your move.");
  await expectTidy(page, "game");

  // The scripted Dungeon Master brings a goblin to anyone who explores.
  await act(page, "I explore the passage.");
  const fight = page.getByRole("region", { name: "Combat" });
  await expect(fight).toBeVisible();
  await expectTidy(page, "fight");
  const kind = page.getByLabel("Action type");
  const strike = page.getByRole("button", { name: "Take action" });
  // Dice are random, so it takes as many rounds as it takes.
  for (let round = 0; round < 40 && await fight.isVisible(); round++) {
    const before = await story(page).count();
    if (await kind.isVisible()) await kind.selectOption({ label: "Attack" });
    await strike.click();
    await expect(story(page)).toHaveCount(before + 1);
  }
  await expect(fight, "a level 5 Fighter beats one goblin").toBeHidden();
  await expect(page.locator(".dice-log .passed").first()).toBeVisible();

  let told = await story(page).count();
  await page.getByRole("button", { name: "Search for loot" }).click();
  await expect(story(page)).toHaveCount(++told); // found or not, the search is told
  await expectTidy(page, "after the search");

  const rest = page.getByRole("region", { name: "Rest" });
  await rest.getByRole("button", { name: "Propose short rest" }).click();
  await expect(rest.getByText("is being planned")).toBeVisible();
  await expectTidy(page, "planning a rest");
  await rest.getByRole("button", { name: "I’m ready" }).click();
  await expect(story(page)).toHaveCount(++told);

  const health = await hitPoints(page).textContent();
  await page.reload();
  await expect(hitPoints(page)).toHaveText(health!);
  await expect(story(page)).toHaveCount(told);

  await page.getByRole("button", { name: "Rulebook" }).click();
  await expect(page.getByRole("dialog", { name: "Rulebook" })).toBeVisible();
  await expectTidy(page, "rulebook");
});
