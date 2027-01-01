import { act, createGame, expect, makeCharacter, story, test } from "../play";
import { expectTidy } from "../tidy";

test("a Rogue sneaks up and takes a goblin by surprise", async ({ page }) => {
  await createGame(page, "The Quiet Road");
  await makeCharacter(page, "Vex", "Rogue", 5);
  // With Expertise even the lowest roll beats a goblin's passive Perception.
  const panel = page.getByLabel("Choose your features", { exact: true });
  await panel.getByRole("checkbox", { name: /Stealth/ }).check();
  await panel.getByRole("checkbox").nth(0).check();
  await panel.getByRole("button", { name: "Choose for good" }).click();
  await expect(panel).toHaveCount(0);

  await page.getByLabel("Action type").selectOption({ label: "Skill or ability check" });
  await page.getByLabel("Skill", { exact: true }).selectOption({ label: "Stealth" });
  await expect(page.getByText(/Creatures you meet next are surprised/)).toBeVisible();
  await expectTidy(page, "about to sneak");
  const before = await story(page).count();
  await page.getByRole("button", { name: "Take action" }).click();
  await expect(story(page)).toHaveCount(before + 1);
  await expect(page.locator(".chip", { hasText: "Sneaking" })).toBeVisible();

  await act(page, "I explore the old road");
  await expect(page.locator(".dice-log li", { hasText: /Goblin 1 taken by surprise/ })).toBeVisible();
  await expect(page.locator(".initiative li", { hasText: "Goblin 1" })).toContainText("surprised");
  await expect(page.locator(".chip", { hasText: "Sneaking" })).toHaveCount(0);
  await expect(page.locator(".chip", { hasText: "Hidden" })).toBeVisible();
  await expectTidy(page, "a surprised goblin");
});

test("a goblin lies in wait for a party that does not sneak", async ({ page }) => {
  await createGame(page, "The Loud Road");
  await makeCharacter(page, "Brum", "Fighter", 1);
  await act(page, "I explore the old road");
  await expect(page.locator(".dice-log li", { hasText: /An ambush by Goblin 1: stealth/ })).toBeVisible();
  await expect(story(page).last()).toContainText("Goblin");
});
