import { act, createGame, expect, makeCharacter, story, test } from "../play";
import { expectTidy } from "../tidy";

test("a Rogue chooses Expertise, hides and strikes", async ({ page }) => {
  await createGame(page, "The Thieves' Road");
  await makeCharacter(page, "Vex", "Rogue", 5);

  const panel = page.getByLabel("Choose your features", { exact: true });
  await expect(panel).toContainText("Expertise: 0/2");
  await expectTidy(page, "features to choose");
  const choose = panel.getByRole("button", { name: "Choose for good" });
  await expect(choose).toBeDisabled();
  await panel.getByRole("checkbox", { name: /Stealth/ }).check();
  await panel.getByRole("checkbox").nth(0).check();
  await choose.click();
  await expect(panel).toHaveCount(0);
  await page.getByRole("tab", { name: "Features" }).click();
  await expect(page.getByText(/^Expertise: your proficiency bonus counts twice for/)).toBeVisible();
  await page.reload(); // it is kept
  await expect(page.getByRole("form", { name: "Your action" })).toBeVisible();
  await expect(panel).toHaveCount(0);

  await act(page, "I explore the old road");
  await page.getByRole("tab", { name: "Combat" }).click();
  await page.getByRole("button", { name: "Use Hide" }).click();
  await expect(page.locator(".dice-log li", { hasText: "Vex tries to hide: stealth" })).toBeVisible();
  await expectTidy(page, "a rogue who has hidden");

  const before = await story(page).count();
  await page.getByLabel("Action type").selectOption({ label: "Attack" });
  await page.getByRole("button", { name: "Take action" }).click();
  await expect(story(page)).toHaveCount(before + 1);
  await expect(story(page).last()).toContainText(/Vex attacks Goblin/);
});

test("a Ranger makes one choice after another", async ({ page }) => {
  await createGame(page, "The Green Border");
  await makeCharacter(page, "Fenn", "Ranger", 3);
  const panel = page.getByLabel("Choose your features", { exact: true });
  for (const [title, pick] of [
    ["Fighting Style", "Archery"], ["Favored enemy", "Undead"], ["Favored terrain", "Forest"],
    ["Hunter's Prey", "Colossus Slayer"],
  ]) {
    await expect(panel).toContainText(`${title}: 0/1`);
    await expectTidy(page, `choosing: ${title}`);
    await panel.getByRole("radio", { name: new RegExp(pick) }).check();
    await panel.getByRole("button", { name: "Choose for good" }).click();
  }
  await expect(panel).toHaveCount(0);
});
